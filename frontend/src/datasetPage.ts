export type Dataset = { id: string; name?: string; description?: string; document_count?: number };
export type DatasetSource = 'console' | 'service';
export type DatasetRequest = { environmentId: string; source: DatasetSource; page: number; limit?: number };
export type DatasetPageBody = { data?: unknown; has_more?: unknown; source?: unknown; environment_id?: unknown; connection_revision?: unknown } | null;
export type DatasetPageState = {
  environmentId: string;
  source: DatasetSource;
  datasets: Dataset[];
  page: number;
  hasMore: boolean;
  revision: string | null;
  error: string;
  stale: boolean;
};

export const DATASET_ERROR_FORMAT = '目录返回格式不符合预期，不能当作成功加载。';
export const DATASET_ERROR_DUPLICATE = '目录返回重复或冲突的知识库标识，已拒绝整页结果；原结果与选择未更改，请重新读取第 1 页。';
export const DATASET_ERROR_ORIGIN = '目录响应来源或环境不匹配，已拒绝整页结果；原结果与选择未更改，请重新读取第 1 页。';
export const DATASET_ERROR_REVISION = '目录读取期间连接修订发生变化，已拒绝本次结果；原结果与选择未更改，请重新读取第 1 页。';
export const DATASET_ERROR_REVISION_FORMAT = '目录返回的连接修订格式不正确，已拒绝本次结果；原结果与选择未更改，请重新读取第 1 页。';
export const DATASET_ERROR_STALE = '目录已失效，请重新读取第 1 页后再继续选择或翻页。';
export const DATASET_ERROR_EMPTY_MORE = '目录返回空页但声明仍有后续数据，请核对实例接口；暂不继续分页。';

export function initialDatasetState(source: DatasetSource, environmentId: string): DatasetPageState {
  return { environmentId, source, datasets: [], page: 0, hasMore: false, revision: null, error: '', stale: false };
}

export function switchDatasetSource(state: DatasetPageState, source: DatasetSource): DatasetPageState {
  return initialDatasetState(source, state.environmentId);
}

export function failDatasetPage(state: DatasetPageState, message: string): DatasetPageState {
  return { ...state, error: message, stale: true };
}

export function datasetRequestUrl(base: string, request: DatasetRequest): string {
  const limit = request.limit ?? 100;
  return `${base}/environments/${encodeURIComponent(request.environmentId)}/datasets?page=${request.page}&limit=${limit}&source=${encodeURIComponent(request.source)}`;
}

function revisionOf(body: DatasetPageBody): { valid: true; value: string | null } | { valid: false } {
  const value = body && body.connection_revision;
  if (value === undefined || value === null) return { valid: true, value: null };
  if (typeof value !== 'string' || value.length === 0 || value.length > 200 || !value.trim()) return { valid: false };
  return { valid: true, value };
}

export function applyDatasetPage(state: DatasetPageState, request: DatasetRequest, body: DatasetPageBody): DatasetPageState {
  if (!body || typeof body !== 'object' || !Array.isArray(body.data) || typeof body.has_more !== 'boolean'
      || body.data.some(d => !d || typeof d !== 'object' || typeof (d as { id?: unknown }).id !== 'string' || !(d as { id: string }).id)) {
    return failDatasetPage(state, DATASET_ERROR_FORMAT);
  }
  if (state.environmentId !== request.environmentId || state.source !== request.source
      || body.environment_id !== request.environmentId || body.source !== request.source) {
    return failDatasetPage(state, DATASET_ERROR_ORIGIN);
  }
  const rows = body.data as Dataset[];
  const revision = revisionOf(body);
  if (!revision.valid) return failDatasetPage(state, DATASET_ERROR_REVISION_FORMAT);
  const bodyRevision = revision.value;
  if (request.page !== 1) {
    if (state.stale || state.page === 0 || request.page !== state.page + 1) {
      return failDatasetPage(state, DATASET_ERROR_STALE);
    }
    if (bodyRevision !== state.revision) {
      return failDatasetPage(state, DATASET_ERROR_REVISION);
    }
  }
  const incoming = new Set(rows.map(d => d.id));
  if (incoming.size !== rows.length) return failDatasetPage(state, DATASET_ERROR_DUPLICATE);
  if (request.page !== 1 && rows.some(d => state.datasets.some(previous => previous.id === d.id))) {
    return failDatasetPage(state, DATASET_ERROR_DUPLICATE);
  }
  if (!rows.length && body.has_more) return failDatasetPage(state, DATASET_ERROR_EMPTY_MORE);
  const datasets = request.page === 1 ? rows : [...state.datasets, ...rows];
  return {
    ...state,
    datasets,
    page: request.page,
    hasMore: body.has_more,
    revision: request.page === 1 ? bodyRevision : state.revision,
    error: '',
    stale: false,
  };
}
