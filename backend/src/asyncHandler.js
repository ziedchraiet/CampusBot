/** Express 4 ne capture pas les promesses rejetées : on les transmet au gestionnaire d'erreurs. */
export const asyncHandler = (fn) => (req, res, next) => Promise.resolve(fn(req, res, next)).catch(next);
