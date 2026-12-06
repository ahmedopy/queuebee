import { ApiError } from './api-error';
import { api, DEMO_MODE, ensureCsrf, toUrl } from './api';

export const MAX_PROFILE_IMAGE_BYTES = 2 * 1024 * 1024;
export const ALLOWED_PROFILE_IMAGE_TYPES = [
  'image/jpeg',
  'image/png',
  'image/webp',
];

function readFileAsDataUrl(file) {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => resolve(reader.result);
    reader.onerror = () => reject(new Error('Unable to read the selected image.'));
    reader.readAsDataURL(file);
  });
}

/**
 * Profile editing is a new, optional backend capability.
 * Existing QueueBee endpoints and their request formats are unchanged.
 *
 * Real backend contract:
 * PATCH /api/v1/auth/profile/ (multipart/form-data)
 *   name: string, email: string, avatar?: File, remove_avatar?: 'true'
 */
export async function saveAccountProfile({ name, email, image, removeAvatar }) {
  if (DEMO_MODE) {
    const avatarData = image ? await readFileAsDataUrl(image) : undefined;

    return api('/auth/profile/', {
      method: 'PATCH',
      data: {
        name,
        email,
        ...(avatarData ? { avatar_data_url: avatarData } : {}),
        ...(removeAvatar ? { remove_avatar: true } : {}),
      },
    });
  }

  const form = new FormData();
  form.append('name', name);
  form.append('email', email);

  if (image) form.append('avatar', image);
  if (removeAvatar && !image) form.append('remove_avatar', 'true');

  const csrfToken = await ensureCsrf();
  let response;

  try {
    response = await fetch(toUrl('/auth/profile/'), {
      method: 'PATCH',
      credentials: 'include',
      cache: 'no-store',
      headers: {
        Accept: 'application/json',
        'X-CSRFToken': csrfToken,
      },
      body: form,
    });
  } catch {
    throw new ApiError('NETWORK_ERROR', 'Unable to reach the server. Your profile was not saved.');
  }

  let body = {};
  if (response.status !== 204) {
    try {
      body = await response.json();
    } catch {
      body = {};
    }
  }

  if (!response.ok) {
    if ([404, 405, 501].includes(response.status)) {
      throw new ApiError(
        'PROFILE_ENDPOINT_UNAVAILABLE',
        'Profile editing is not enabled on this backend yet. Your changes were not saved.',
        response.status,
      );
    }

    throw new ApiError(
      body.code || `HTTP_${response.status}`,
      body.detail || body.message || 'Unable to update your account.',
      response.status,
      body.fields || {},
      body,
    );
  }

  return body;
}
