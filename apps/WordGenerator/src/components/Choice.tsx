import React from 'react';

/** One of several, as the site's row of chips: the chosen one is pressed. */
export function Choice<K extends string | number>({ label, options, value, onChange }: {
  label: string; options: [K, React.ReactNode][]; value: K; onChange: (v: K) => void;
}) {
  return (
    <div className="chips" role="group" aria-label={label}>
      {options.map(([v, text]) => (
        <button key={v} type="button" className="chip" aria-pressed={v === value} onClick={() => onChange(v)}>{text}</button>
      ))}
    </div>
  );
}
