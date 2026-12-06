import CustomerAppointmentPreview from '@/components/customer-appointment-preview';

export const metadata = {
  title: 'Appointment design preview',
  description: 'Illustrative booking and check-in workflow. No live reservations.',
  robots: { index: false, follow: false },
};

export default function Page() {
  return <CustomerAppointmentPreview />;
}
