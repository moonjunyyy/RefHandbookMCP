import React, { useLayoutEffect, useRef } from 'react';
import { settle } from '/auth/static/site.js';

/** One of several, as the site's tray of choices: the chosen one is raised. */
export function Choice<K extends string | number>({ label, options, value, onChange }: {
  label: string; options: [K, React.ReactNode][]; value: K; onChange: (v: K) => void;
}) {
  const row = useRef<HTMLDivElement>(null);
  useLayoutEffect(() => { if (row.current) settle(row.current); }, [value]);
  return (
    <div className="segs" role="group" aria-label={label} ref={row}>
      {options.map(([v, text]) => (
        <button key={v} type="button" aria-pressed={v === value} onClick={() => onChange(v)}>{text}</button>
      ))}
    </div>
  );
}
