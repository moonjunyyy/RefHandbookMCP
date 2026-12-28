# A model to fit to data
WHEN: a formula or a model is fitted to measurements to get its parameters or to predict
KEYS: curve fitting; regression; least squares; parameter estimation; residuals; fit a model; measurements; 피팅; 곡선을 맞춰; 회귀; 최소제곱; 파라미터를 뽑아; 측정값; 잔차
GOAL: parameters with their intervals, from a model whose misfit was looked at
TAGS: skill data
SOURCE: NIST/SEMATECH e-Handbook, section 4.4 (public domain), reworded.

1. Write the model, what each parameter means and its possible range. Which are known from elsewhere and not to be fitted?
2. Write how the noise enters (the same for each point, growing with the value, from run to run): it decides what is minimized.
3. Fit made-up data with known parameters first. If they do not come back, these data cannot give them: fewer parameters, or other measurements.
4. Fit from several starting points. Say so if they end apart.
5. Plot what is left over against each input, the fitted value and the order of measurement. A pattern is what the model does not hold; R² does not show it.
6. Give each parameter its interval (resample the units and fit again), and the pairs that trade off.
7. IF it is to be stated as a law: the inputs that were never varied are varied >> sys-one-sample
