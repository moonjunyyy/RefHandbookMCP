# Signal and inverse problem checks
WHEN: the objects are latent states, forward operators, sampling, observations or reconstructions
KEYS: signal checks; inverse problem; forward model; identifiability; Fourier; sampling; 신호; 역문제; 식별
GOAL: the forward model decides identifiability before any inverse method, and each parameter is reported with its uncertainty and degeneracy

1. From the user's givens only: the latent parameters, the forward process, the sampling process, the observation model.
2. Forward first: design no inverse method before the forward model decides identifiability.
3. In order: latent parameters, forward operator, sampling and aliasing, invariants under observation, identifiable combinations, degeneracies, estimator, uncertainty, reconstruction check.
4. Can two distinct latent states give the same observation? If yes characterize the class; if no state the conditions that guarantee uniqueness.
5. Fourier: keep magnitude, phase, frequency, orientation, conjugate symmetry and sampling geometry apart. Phase is dropped only when proven irrelevant to what is asked.
6. Report a parameter with its uncertainty and its degeneracy, never a bare estimate.
