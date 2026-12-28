# Demo Clinic Appointment & Triage Knowledge Base

## Overview
Demo Clinic handles patient appointment scheduling and nurse triage over voice and WebSocket channels.

## Booking Flow
1. Greet the caller and ask whether they want to book an appointment or speak with a triage nurse.
2. Collect the preferred day of the week (`monday` through `friday`, or DTMF `1`-`5`).
3. Collect the preferred time window (`morning` or `afternoon`, or DTMF `1`-`2`).
4. Confirm the day and time window before dispatching the booking API (`POST http://mock-reservation-api:8080/v1/appointments`).
5. On confirmation, book the appointment and thank the caller.

## Escalation & Recovery
- If the caller asks for a nurse, clinician, or operator (or presses `0`), transfer to `sip:nurse@demo-clinic.local`.
- If input cannot be resolved deterministically or via JEPA fallback, prompt for retry or DTMF `0` transfer.
