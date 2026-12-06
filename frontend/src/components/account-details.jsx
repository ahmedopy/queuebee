'use client';

import Image from 'next/image';
import { useEffect, useState } from 'react';
import { Camera, ChevronDown, LockKeyhole, Trash2 } from 'lucide-react';

import { Button, ErrorNotice, Field, Modal } from '@/components/ui';
import { api } from '@/lib/api';
import {
  ALLOWED_PROFILE_IMAGE_TYPES,
  MAX_PROFILE_IMAGE_BYTES,
  saveAccountProfile,
} from '@/lib/profile-api';

function profileName(user) {
  return user?.name || [user?.first_name, user?.last_name].filter(Boolean).join(' ');
}

export function AccountAvatar({ user, src, size = 40 }) {
  const image = src === undefined ? user?.avatar_url : src;
  const initials = (profileName(user) || user?.email || 'U').trim().charAt(0).toUpperCase();

  return (
    <span className="account-avatar" style={{ width: size, height: size }}>
      {
        image
          ? (
            <Image
              src={image}
              alt="Account profile"
              width={size}
              height={size}
              sizes={`${size}px`}
              unoptimized
              className="account-avatar-image"
            />
          )
          : (
            initials
          )
      }
    </span>
  );
}

export default function AccountDetails({ open, onClose, user, onSaved }) {
  const [name, setName] = useState('');
  const [email, setEmail] = useState('');
  const [image, setImage] = useState(null);
  const [previewUrl, setPreviewUrl] = useState(null);
  const [removeAvatar, setRemoveAvatar] = useState(false);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState(null);

  const [currentPassword, setCurrentPassword] = useState('');
  const [newPassword, setNewPassword] = useState('');
  const [confirmPassword, setConfirmPassword] = useState('');
  const [changingPassword, setChangingPassword] = useState(false);
  const [passwordError, setPasswordError] = useState(null);
  const [passwordSuccess, setPasswordSuccess] = useState(false);

  useEffect(() => {
    // Clear sensitive fields whenever the dialog opens or closes.
    setCurrentPassword('');
    setNewPassword('');
    setConfirmPassword('');
    setChangingPassword(false);
    setPasswordError(null);
    setPasswordSuccess(false);

    if (!open) return;

    setName(profileName(user));
    setEmail(user?.email || '');
    setImage(null);
    setRemoveAvatar(false);
    setError(null);
  }, [open, user]);

  useEffect(() => {
    if (!image) {
      setPreviewUrl(null);
      return;
    }

    const objectUrl = URL.createObjectURL(image);
    setPreviewUrl(objectUrl);
    return () => URL.revokeObjectURL(objectUrl);
  }, [image]);

  function handleImageChange(event) {
    const file = event.target.files?.[0];
    if (!file) return;

    if (!ALLOWED_PROFILE_IMAGE_TYPES.includes(file.type)) {
      setError(new Error('Choose a JPG, PNG, or WebP image.'));
      event.target.value = '';
      return;
    }

    if (file.size > MAX_PROFILE_IMAGE_BYTES) {
      setError(new Error('The profile image must be smaller than 2 MB.'));
      event.target.value = '';
      return;
    }

    setImage(file);
    setRemoveAvatar(false);
    setError(null);
    event.target.value = '';
  }

  async function handleSave(event) {
    event.preventDefault();
    if (saving || changingPassword) return;

    const cleanName = name.trim();
    const cleanEmail = email.trim().toLowerCase();

    if (cleanName.length > 80) {
      setError(new Error('Name must be 80 characters or fewer.'));
      return;
    }

    if (!/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(cleanEmail)) {
      setError(new Error('Enter a valid email address.'));
      return;
    }

    setSaving(true);
    setError(null);

    try {
      await saveAccountProfile({
        name: cleanName,
        email: cleanEmail,
        image,
        removeAvatar,
      });
      await onSaved(); // Re-read /auth/me/ so the navbar shows server-confirmed data.
      onClose();
    } catch (requestError) {
      setError(requestError);
    } finally {
      setSaving(false);
    }
  }

  async function handlePasswordChange(event) {
    event.preventDefault();
    if (changingPassword || saving) return;

    setPasswordError(null);
    setPasswordSuccess(false);

    if (!currentPassword) {
      setPasswordError(new Error('Enter your current password.'));
      return;
    }

    if (newPassword.length < 8) {
      setPasswordError(new Error('Use at least 8 characters for the new password.'));
      return;
    }

    if (newPassword !== confirmPassword) {
      setPasswordError(new Error('New passwords do not match.'));
      return;
    }

    setChangingPassword(true);

    try {
      // Reuse the existing Django password-change endpoint and CSRF handling.
      await api('/auth/change-password/', {
        method: 'POST',
        data: {
          current_password: currentPassword,
          new_password: newPassword,
        },
      });

      setCurrentPassword('');
      setNewPassword('');
      setConfirmPassword('');
      setPasswordSuccess(true);
    } catch (requestError) {
      setPasswordError(requestError);
    } finally {
      setChangingPassword(false);
    }
  }

  return (
    <Modal
      open={open}
      onClose={saving || changingPassword ? undefined : onClose}
      title="Account details"
      description="Update your profile information, photo, or password."
    >
      <form onSubmit={handleSave} className="account-details-form">
        <div className="account-photo-field">
          <AccountAvatar
            user={user}
            src={removeAvatar ? null : previewUrl || user?.avatar_url || null}
            size={64}
          />

          <div className="account-photo-controls">
            <label className="btn btn-outline btn-sm account-upload-button">
              <Camera size={15} aria-hidden="true" />
              Choose photo
              <input
                className="account-file-input"
                type="file"
                accept="image/jpeg,image/png,image/webp"
                onChange={handleImageChange}
                disabled={saving || changingPassword}
                aria-label="Choose account profile photo"
              />
            </label>

            {(user?.avatar_url || image) && !removeAvatar && (
              <button
                type="button"
                className="account-remove-photo"
                disabled={saving || changingPassword}
                onClick={() => {
                  setImage(null);
                  setRemoveAvatar(true);
                }}
              >
                <Trash2 size={14} /> Remove photo
              </button>
            )}
            <small>JPG, PNG, or WebP · Max 2 MB</small>
          </div>
        </div>

        <Field label="Full name">
          <input
            type="text"
            value={name}
            onChange={(event) => setName(event.target.value)}
            maxLength={80}
            autoComplete="name"
            placeholder="Your name"
            disabled={saving || changingPassword}
          />
        </Field>

        <Field label="Email address" required>
          <input
            type="email"
            value={email}
            onChange={(event) => setEmail(event.target.value)}
            autoComplete="email"
            required
            disabled={saving || changingPassword}
          />
        </Field>

        <p className="account-details-hint">
          Your business role is assigned by the business owner and cannot be edited here.
          An email change may require verification depending on server policy.
        </p>

        <ErrorNotice error={error} />

        <div className="account-details-actions">
          <Button
            type="button"
            variant="outline"
            onClick={onClose}
            disabled={saving || changingPassword}
          >
            Cancel
          </Button>
          <Button type="submit" loading={saving} disabled={changingPassword}>
            Save changes
          </Button>
        </div>
      </form>

      <details className="account-password-section">
        <summary className="account-password-toggle">
          <span className="account-password-heading">
            <LockKeyhole size={17} aria-hidden="true" />
            Change password
          </span>
          <ChevronDown size={17} aria-hidden="true" />
        </summary>

        <form
          className="account-password-form"
          onSubmit={handlePasswordChange}
          autoComplete="on"
        >
          <Field label="Current password" required>
            <input
              type="password"
              value={currentPassword}
              onChange={(event) => {
                setCurrentPassword(event.target.value);
                setPasswordSuccess(false);
              }}
              autoComplete="current-password"
              required
              disabled={saving || changingPassword}
            />
          </Field>

          <Field label="New password" helper="At least 8 characters." required>
            <input
              type="password"
              value={newPassword}
              onChange={(event) => {
                setNewPassword(event.target.value);
                setPasswordSuccess(false);
              }}
              autoComplete="new-password"
              minLength={8}
              required
              disabled={saving || changingPassword}
            />
          </Field>

          <Field label="Confirm new password" required>
            <input
              type="password"
              value={confirmPassword}
              onChange={(event) => {
                setConfirmPassword(event.target.value);
                setPasswordSuccess(false);
              }}
              autoComplete="new-password"
              minLength={8}
              required
              disabled={saving || changingPassword}
            />
          </Field>

          <ErrorNotice error={passwordError} />

          {passwordSuccess && (
            <p className="account-password-success" role="status">
              Password updated successfully.
            </p>
          )}

          <div className="account-details-actions">
            <Button type="submit" loading={changingPassword} disabled={saving}>
              Update password
            </Button>
          </div>
        </form>
      </details>
    </Modal>
  );
}
