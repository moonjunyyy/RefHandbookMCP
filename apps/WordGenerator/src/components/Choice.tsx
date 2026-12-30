import React, { useLayoutEffect, useRef } from 'react';
import { settle } from '/auth/static/site.js';
import { num } from '../utils/format';

/** One of several, as the site's tray of choices: the chosen one is raised. The third of an option: how many it holds. */
export function Choice<K extends string | number>({ label, options, value, onChange }: {
  label: string; options: [K, React.ReactNode, number?][]; value: K; onChange: (v: K) => void;
}) {
  const row = useRef<HTMLDivElement>(null);
  useLayoutEffect(() => { if (row.current) settle(row.current); }, [value]);
  return (
    <div className="segs" role="group" aria-label={label} ref={row}>
      {options.map(([v, text, n]) => (
        <button key={v} type="button" aria-pressed={v === value} onClick={() => onChange(v)}>{text}{n !== undefined && <span className="badge">{num(n)}</span>}</button>
      ))}
    </div>
  );
}
