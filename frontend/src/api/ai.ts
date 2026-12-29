import { apiClient } from '../lib/api-client';

export interface LambdaLabel {
  name: string;
  type: string;
}

export interface LambdaFunction {
  id: string;
  name: string;
  kind?: string;
  type?: string;
  framework?: string;
  description?: string;
  labels?: LambdaLabel[];
  status?: string;
}

export interface LambdaAnnotationResult {
  id?: string;
  kind?: 'ocr' | 'face' | string;
  shape?: 'rectangle' | 'polygon' | string;
  points?: number[][] | number[];
  bbox?: [number, number, number, number];
  transcription?: string | null;
  text?: string | null;
  confidence?: number;
  label?: string;
}

export interface LambdaInferenceMetrics {
  inference_ms?: number;
  ram_mb?: number;
  vram_mb?: number;
}

export interface LambdaInvokeResponse {
  function_id: string;
  image_file_name: string;
  annotations: LambdaAnnotationResult[];
  metrics: LambdaInferenceMetrics;
}

export interface LambdaRequest {
  id: string;
  function_id: string;
  task_id: string;
  status: 'queued' | 'started' | 'finished' | 'failed' | 'cancelled';
  total_images: number;
  processed_images: number;
  progress: number;
  metrics: LambdaInferenceMetrics & Record<string, unknown>;
  error?: string | null;
  created_at: string;
  updated_at: string;
  results?: unknown[];
}

export interface NativeFunction {
  id: string;
  name: string;
  provider: string;
  url: string;
  has_api_key?: boolean;
  kind: string;
  description: string;
  labels: unknown[];
  created_at: string;
  updated_at: string;
}

// 1. GET /api/lambda/functions
export async function listLambdaFunctionsApi(): Promise<LambdaFunction[]> {
  const { data } = await apiClient.get<LambdaFunction[] | { results?: LambdaFunction[] }>(
    '/lambda/functions',
  );
  return Array.isArray(data) ? data : (data.results ?? []);
}

// 2. GET /api/lambda/functions/<func_id>
export async function getLambdaFunctionApi(funcId: string): Promise<LambdaFunction> {
  const { data } = await apiClient.get<LambdaFunction>(
    `/lambda/functions/${encodeURIComponent(funcId)}`,
  );
  return data;
}

// 3. POST /api/lambda/functions/<func_id>/invoke (and alias POST /api/lambda/functions/<func_id>)
export async function invokeLambdaFunctionApi(
  funcId: string,
  payload: { imageId?: string; file?: File; saveToDb?: boolean },
): Promise<LambdaInvokeResponse> {
  if (payload.file) {
    const formData = new FormData();
    formData.append('image', payload.file);
    if (payload.saveToDb) {
      formData.append('save_to_db', 'true');
    }
    const { data } = await apiClient.post<LambdaInvokeResponse>(
      `/lambda/functions/${encodeURIComponent(funcId)}/invoke`,
      formData,
    );
    return data;
  }

  const { data } = await apiClient.post<LambdaInvokeResponse>(
    `/lambda/functions/${encodeURIComponent(funcId)}/invoke`,
    {
      image_id: payload.imageId,
      save_to_db: Boolean(payload.saveToDb),
    },
  );
  return data;
}

// 4. GET /api/lambda/requests
export async function listLambdaRequestsApi(): Promise<LambdaRequest[]> {
  const { data } = await apiClient.get<LambdaRequest[] | { results?: LambdaRequest[] }>(
    '/lambda/requests',
  );
  return Array.isArray(data) ? data : (data.results ?? []);
}

// 5. POST /api/lambda/requests
export async function createLambdaRequestApi(payload: {
  function_id: string;
  task_id: string;
}): Promise<LambdaRequest> {
  const { data } = await apiClient.post<LambdaRequest>('/lambda/requests', payload);
  return data;
}

// 6. GET /api/lambda/requests/<request_id>
export async function getLambdaRequestApi(requestId: string): Promise<LambdaRequest> {
  const { data } = await apiClient.get<LambdaRequest>(
    `/lambda/requests/${encodeURIComponent(requestId)}`,
  );
  return data;
}

// 7. DELETE /api/lambda/requests/<request_id>
export async function cancelLambdaRequestApi(requestId: string): Promise<void> {
  await apiClient.delete(`/lambda/requests/${encodeURIComponent(requestId)}`);
}

// 8. GET /api/functions/
export async function listNativeFunctionsApi(): Promise<NativeFunction[]> {
  const { data } = await apiClient.get<NativeFunction[] | { results?: NativeFunction[] }>(
    '/functions/',
  );
  return Array.isArray(data) ? data : (data.results ?? []);
}

// 9. POST /api/functions/
export async function createNativeFunctionApi(payload: {
  name: string;
  provider?: string;
  url?: string;
  apiKey?: string;
  kind?: string;
  description?: string;
  labels?: unknown[];
  previewImage?: File | null;
}): Promise<NativeFunction> {
  if (payload.previewImage) {
    const formData = new FormData();
    formData.append('name', payload.name);
    if (payload.provider) formData.append('provider', payload.provider);
    if (payload.url) formData.append('url', payload.url);
    if (payload.apiKey) formData.append('api_key', payload.apiKey);
    if (payload.kind) formData.append('kind', payload.kind);
    if (payload.description) formData.append('description', payload.description);
    formData.append('preview_image', payload.previewImage);
    const { data } = await apiClient.post<NativeFunction>('/functions/', formData);
    return data;
  }

  const { data } = await apiClient.post<NativeFunction>('/functions/', {
    name: payload.name,
    provider: payload.provider,
    url: payload.url,
    api_key: payload.apiKey,
    kind: payload.kind,
    description: payload.description,
    labels: payload.labels ?? [],
  });
  return data;
}

// POST /api/functions/<function_id>/invoke
export async function invokeNativeFunctionApi(
  functionId: string,
  payload: { imageId?: string; file?: File; saveToDb?: boolean },
): Promise<LambdaInvokeResponse> {
  if (payload.file) {
    const formData = new FormData();
    formData.append('image', payload.file);
    if (payload.saveToDb) {
      formData.append('save_to_db', 'true');
    }
    const { data } = await apiClient.post<LambdaInvokeResponse>(
      `/functions/${encodeURIComponent(functionId)}/invoke`,
      formData,
    );
    return data;
  }

  const { data } = await apiClient.post<LambdaInvokeResponse>(
    `/functions/${encodeURIComponent(functionId)}/invoke`,
    {
      image_id: payload.imageId,
      save_to_db: Boolean(payload.saveToDb),
    },
  );
  return data;
}

// 10. GET /api/functions/<function_id>
export async function getNativeFunctionApi(functionId: string): Promise<NativeFunction> {
  const { data } = await apiClient.get<NativeFunction>(
    `/functions/${encodeURIComponent(functionId)}`,
  );
  return data;
}

// 11. DELETE /api/functions/<function_id>
export async function deleteNativeFunctionApi(functionId: string): Promise<void> {
  await apiClient.delete(`/functions/${encodeURIComponent(functionId)}`);
}

// 12. GET /api/functions/<function_id>/preview
export function getNativeFunctionPreviewUrl(functionId: string): string {
  return `/api/functions/${encodeURIComponent(functionId)}/preview`;
}
