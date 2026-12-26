# A law fitted at one sample of the inputs not varied
WHEN: a scaling law or closed form is about to be stated for a computed or measured quantity, and the runs behind it varied only some of the inputs
KEYS: scaling law; fit; empirical formula; coefficient drifts; ratio is not constant; held fixed; generality; 경험식; 스케일링 법칙; 계수가 달라진다; 표본 하나; 일반성
GOAL: whether the law is the system's or the sample's is decided before it is written down

1. List every input (state, parameters, orientation, initial data, step sizes, seed) in two columns: varied / held fixed.
2. Vary each input that was held fixed over a random sample, 20 draws or more over a wide range, at two or more settings of the varied ones, with the same draws at each.
3. Write the pass criterion before reading the table: for a product law, the draws' correlation across settings above 0.9 and a residual under 10 % of the range.
4. IF it fails: the law is recorded as bound to its sample, which is named, and whoever was told otherwise is told >> sys-correction
5. IF it passes: state the law with the tested range of every input, those once fixed included.
! Agreement over many points of the varied inputs says nothing about the others.
