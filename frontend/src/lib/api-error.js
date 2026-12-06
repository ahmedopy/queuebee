export class ApiError extends Error {
  constructor(code,detail,status=0,fields={},payload={}) {
    super(detail || 'Something went wrong. Please try again.');
    this.name='ApiError';
    this.code=code||'REQUEST_FAILED';
    this.status=status;
    this.fields=fields||{};
    this.payload=payload;
  }
}
