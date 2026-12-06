'use client';

import { CheckCheck, TimerOff } from 'lucide-react';
import { Button } from '@/components/ui';

// Same existing actions, routes and pending-state guards as the live queue.
export default function QueueTicketActions({ ticket, canEdit, busy, act }) {
  if (!canEdit) return null;

  return (
    <>
      {ticket.status === 'CALLED' && (
        <div className="button-row">
          <Button
            icon={CheckCheck}
            size="sm"
            disabled={!!busy}
            loading={busy === `start-${ticket.id}`}
            onClick={() => act(`start-${ticket.id}`, `/tickets/${ticket.id}/start/`)}
          >
            Start service
          </Button>
          <Button
            icon={TimerOff}
            size="sm"
            variant="danger-outline"
            disabled={!!busy}
            onClick={() => act(`no-${ticket.id}`, `/tickets/${ticket.id}/no-show/`)}
          >
            No-show
          </Button>
        </div>
      )}
      {ticket.status === 'SERVING' && (
        <div className="button-row">
          <Button
            icon={CheckCheck}
            size="sm"
            disabled={!!busy}
            loading={busy === `finish-${ticket.id}`}
            onClick={() => act(`finish-${ticket.id}`, `/tickets/${ticket.id}/complete/`)}
          >
            Complete service
          </Button>
        </div>
      )}
    </>
  );
}
