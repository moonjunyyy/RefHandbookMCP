# A number or a sequence to recognize
WHEN: a computed number or the first terms of a sequence are known, and what they are is not
KEYS: closed form; constant; identify the number; integer sequence; OEIS; PSLQ; next term; 무슨 상수; 닫힌 꼴; 닫힌형; 수열; 이 값이 뭔지; 이 수열이 뭐야
GOAL: a form or a name, with how much more it explains than it uses
TAGS: skill math

1. Get the number to 30 digits or more: with few digits anything fits.
2. IF it is not known how many of its digits hold: that comes first >> sys-digits
3. run(name='identify-number', inputs={'value': '<digits>', 'basis': 'pi**2 log(2) zeta(3)'}): exact relations over the constants named, roots of small polynomials, each with the digits it explains and the digits it uses.
4. Believe a form only if it explains many more digits than its own coefficients hold. Then check it at twice the digits.
5. A sequence: eight exact terms or more. curl -s 'https://oeis.org/search?q=1,2,5,14,42&fmt=json' | jq '.[:3][] | {number, name}'. Read the definition and where it starts.
6. A match is a conjecture. It says where a proof may be found, and is not one.
