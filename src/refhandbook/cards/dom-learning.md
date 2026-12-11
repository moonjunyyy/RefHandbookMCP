# Learning systems checks
WHEN: the objects are models, objectives, estimators, optimization dynamics or their geometry
KEYS: learning checks; ML; optimization; gradient; estimator; parameter space; 학습; 최적화; 추정량
GOAL: the spaces, the derivatives and the estimators are kept apart, and nothing is completed beyond what the user gave

1. From the user's givens only, and separately: data space and parameter space, the model, the objective, the probability model, the optimization dynamics, the geometry of each space, what is observed and what is latent.
2. For each derivative: the variable differentiated, what is held fixed, total or partial, dependence through intermediates, the tensor shape. A scalar standing in for a tensor is proxy(X).
3. For each theoretical quantity: observable, exactly computable or estimable; by what estimator, with what bias, variance and cost; how it enters training.
4. Keep apart: mathematical consistency, optimization feasibility, statistical identifiability, empirical usefulness.
5. Do not identify data-space geometry with parameter-space geometry, or an estimate with the true quantity.
6. Do not complete a rank-deficient estimate (damping, preconditioners, priors) without a user premise: act on the supported subspace only.
