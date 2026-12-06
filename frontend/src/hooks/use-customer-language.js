'use client';

import { usePreviewState } from './use-preview-state';
import { customerText } from '@/lib/customer-language.mjs';

export function useCustomerLanguage() {
  const [language, setLanguage] = usePreviewState('customer-language', 'en');
  return { language, setLanguage, t: text => customerText(language, text) };
}
