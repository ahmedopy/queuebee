// Read-only bounded snapshot for configuration summaries. The shared API client
// and its existing pagination behavior remain unchanged for other screens.
export async function readCompleteConfiguration(read, path, params) {
  const rows = [];
  for (let page = 1; page <= 20; page += 1) {
    const result = await read(path, { params: { ...params, page, page_size: 100 } });
    if (Array.isArray(result)) return page === 1 && result.length <= 2000 && result.every(row => row?.id != null) && new Set(result.map(row => String(row.id))).size === result.length ? result : null;
    if (!Array.isArray(result?.results) || result.results.length > 100) return null;
    rows.push(...result.results);
    if (!result.next) {
      if (Number.isInteger(result.count) && result.count !== rows.length) return null;
      if (rows.some(row => row?.id == null) || new Set(rows.map(row => String(row.id))).size !== rows.length) return null;
      return rows;
    }
    if (!result.results.length) return null;
  }
  return null;
}
