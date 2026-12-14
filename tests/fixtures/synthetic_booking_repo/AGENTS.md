# Agent Guidelines for Synthetic Booking Service

- Never mutate booking records without writing an audit event.
- All currency amounts are stored in integer minor units (cents).
- Refund eligibility must pass through `RefundCalculator.is_refundable`.
