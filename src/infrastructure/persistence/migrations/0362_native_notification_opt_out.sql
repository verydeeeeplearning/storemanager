-- Preserve a preference suppression without claiming publication failure or consuming a send.
ALTER TABLE notification_reminder_attempts DROP CONSTRAINT notification_reminder_outcome;
ALTER TABLE notification_reminder_attempts
  ADD CONSTRAINT notification_reminder_opt_out_outcome CHECK (
    (disposition='admitted' AND suppression_reason IS NULL AND retry_at IS NULL
      AND (notification_ref IS NOT NULL)::integer+(outbox_ref IS NOT NULL)::integer=1)
    OR (disposition='suppressed' AND native_receipt_id IS NOT NULL
      AND notification_ref IS NULL AND outbox_ref IS NULL
      AND suppression_reason IS NOT NULL
      AND suppression_reason IN ('cooldown','repeat_limit','pending_outcome','legacy_outcome',
                                'publication_failed','opt_out'))
  );
