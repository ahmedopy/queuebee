"""Bounded XLSX parsing, no formula execution, reuse the existing CSV import path."""
import csv,io,zipfile
from rest_framework.exceptions import ValidationError
from .bulk_setup import COLUMNS

def library():
    try:
        import openpyxl
        return openpyxl
    except ImportError:
        from rest_framework.exceptions import APIException
        exc=APIException("Excel support requires the optional openpyxl dependency.")
        exc.status_code=503
        raise exc

def workbook_bytes(sheets):
    book=library().Workbook(write_only=True)
    for name,rows in sheets.items():
        ws=book.create_sheet(name)
        for row in rows: ws.append(list(row))
    out=io.BytesIO();book.save(out);book.close()
    return out.getvalue()

def workbook_to_csv(content):
    if len(content)>1_800_000: raise ValidationError("Workbook must be at most 1.8 MB.")
    try:
        with zipfile.ZipFile(io.BytesIO(content)) as z:
            infos=z.infolist()
            if len(infos)>100 or sum(i.file_size for i in infos)>10_000_000 or any(i.flag_bits&1 for i in infos):
                raise ValidationError("Workbook exceeds safe decompression limits.")
            names=z.namelist()
            if len(names)!=len(set(names)) or any("vbaProject" in n or "externalLinks" in n or n.endswith(".bin") for n in names):
                raise ValidationError("Macros, duplicate archive members and external links are not accepted.")
            # Reject DTDs/entities before parsing; protect against hostile XML expansion.
            for n in names:
                if n.endswith((".xml",".rels")):
                    raw=z.read(n).upper().replace(b"\x00",b"")
                    if b"<!DOCTYPE" in raw or b"<!ENTITY" in raw:
                        raise ValidationError("Unsafe XML is not accepted.")
        wb=library().load_workbook(io.BytesIO(content),read_only=True,data_only=False,keep_links=False)
    except ValidationError: raise
    except (zipfile.BadZipFile,ValueError,KeyError,OSError) as exc:
        raise ValidationError("Invalid XLSX workbook.") from exc
    except Exception as exc:
        # Missing parser deliberately remains a service-unavailable error.
        from rest_framework.exceptions import APIException
        if isinstance(exc,APIException): raise
        raise ValidationError("Cannot parse XLSX workbook.") from exc
    result={};count=0
    try:
        if not wb.sheetnames or set(wb.sheetnames)-set(COLUMNS):
            raise ValidationError("Use the supported template sheet names.")
        for ws in wb.worksheets:
            if (ws.max_row or 0)>501 or (ws.max_column or 0)>len(COLUMNS[ws.title]):
                raise ValidationError("Workbook exceeds row or column limits.")
            out=io.StringIO();writer=csv.writer(out)
            ws.reset_dimensions()
            width=len(COLUMNS[ws.title])
            for index,cells in enumerate(ws.iter_rows(),1):
                if index>501 or any(c.value is not None for c in cells[width:]):
                    raise ValidationError("Workbook exceeds template dimensions.")
                row=[]
                for cell in cells[:width]:
                    if cell.data_type in ("f","e"): raise ValidationError("Formulas and error cells are not allowed.")
                    value=cell.value
                    if value is not None and not isinstance(value,(str,int,float)):
                        raise ValidationError("Use text and numeric values only.")
                    if isinstance(value,float) and value.is_integer(): value=int(value)
                    row.append("" if value is None else str(value))
                row+=[""]*(width-len(row))
                if index==1 or any(x.strip() for x in row):
                    if index!=1: count+=1
                    if count>500: raise ValidationError("At most 500 combined records.")
                    writer.writerow(row)
            result[ws.title]=out.getvalue()
    finally: wb.close()
    return result
