'use client';

import { useCustomerLanguage } from '@/hooks/use-customer-language';

export default function CustomerLanguageSwitch() {
  const { language, setLanguage } = useCustomerLanguage();
  return (
    <select aria-label="Customer language / ভাষা" value={language} onChange={event => setLanguage(event.target.value)} style={{ minHeight: 44, width: 'auto' }}>
      <option value="en">English</option>
      <option value="bn">বাংলা</option>
    </select>
  );
}
