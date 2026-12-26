# Design a screen: type and structure
WHEN: the code of a screen is written from a plan already compared with the defaults
KEYS: CSS specificity; type scale; line length; responsive; 글자 크기 단계; 줄 길이; 반응형 뼈대; 여백이 겹친다
GOAL: a screen that reads by its type and structure alone; ornament comes after

1. Declare the plan's colors, type and spacing as variables; the code below uses only those. The dark look changes only their values.
2. Set about five text sizes, each with its weight and line height. Treat a heading as an element of the screen, not a container for content.
3. Bound the width of body text by characters: at most 80 Latin, 50 Hangul.
4. Use a line, border, number or label only when you can say what about the content it tells. Number only what is an order.
5. Give margins from one side only, the section or the part, and see that their rules do not cancel each other.
6. Write the layout that works at 390px first and extend it to wider widths. A wide table or code scrolls inside its own box.
