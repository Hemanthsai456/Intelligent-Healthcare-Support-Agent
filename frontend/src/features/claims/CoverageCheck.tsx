// First step of a claim or an authorization request: find the member's coverage, then choose a service.
import { useId, type FormEvent } from "react";

import { Alert, Button, TextField } from "../../components/ui";
import type { Eligibility } from "../../types/api";

export const OTHER = "__other__";
export const today = () => new Date().toISOString().slice(0, 10);

export function CoverageCheck({ member, date, dateLabel, min, max, checked, busy, onMember, onDate, onCheck }: {
  member: string; date: string; dateLabel: string; min?: string; max?: string; checked: boolean; busy: boolean;
  onMember: (value: string) => void; onDate: (value: string) => void; onCheck: () => void;
}) {
  const submit = (e: FormEvent) => {
    e.preventDefault();
    onCheck();
  };
  return (
    <form className="inline-form" onSubmit={submit}>
      <TextField label="Member number" placeholder="SYN-M-000001" value={member} required pattern="[Ss][Yy][Nn]-[Mm]-[0-9]{6}"
        title="Use the format SYN-M-000001" autoComplete="off" onChange={(e) => onMember(e.target.value)} />
      <TextField label={dateLabel} type="date" value={date} min={min} max={max} required onChange={(e) => onDate(e.target.value)} />
      <Button type="submit" variant={checked ? "secondary" : "primary"} busy={busy && !checked}>Check coverage</Button>
    </form>
  );
}

export function CoverageResult({ eligibility }: { eligibility: Eligibility }) {
  return (
    <Alert tone={eligibility.covered ? "success" : "warning"} title={eligibility.covered ? "Covered on this date" : "Not covered on this date"}>
      {eligibility.plan_name}. {!eligibility.covered && `${eligibility.reason} You can still submit; the insurer decides.`}
    </Alert>
  );
}

export function ServiceFields({ eligibility, service, other, onService, onOther }: {
  eligibility: Eligibility; service: string; other: string; onService: (value: string) => void; onOther: (value: string) => void;
}) {
  const id = useId();
  return (
    <>
      <div className="field">
        <label htmlFor={id}>Service</label>
        <select id={id} value={service} onChange={(e) => onService(e.target.value)}>
          {eligibility.services.map((s) => (
            <option key={s.service_name} value={s.service_name}>
              {s.service_name}{s.prior_auth_required ? " (prior authorization)" : ""}
            </option>
          ))}
          <option value={OTHER}>Another service, not in the plan</option>
        </select>
      </div>
      {service === OTHER && (
        <TextField label="Name of the service" value={other} onChange={(e) => onOther(e.target.value)} required minLength={2} maxLength={150} />
      )}
    </>
  );
}
