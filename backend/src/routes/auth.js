import bcrypt from 'bcryptjs';
import { Router } from 'express';
import jwt from 'jsonwebtoken';

import { asyncHandler } from '../asyncHandler.js';

const EMAIL_RE = /^[^\s@]+@[^\s@]+\.[^\s@]+$/;

const publicUser = (u) => ({ id: u.id, email: u.email, fullName: u.full_name, role: u.role });

export const authRouter = ({ repo, config, auth }) => {
  const router = Router();
  const sign = (user) =>
    jwt.sign({ sub: user.id, role: user.role }, config.jwtSecret, { expiresIn: config.jwtExpiresIn });

  router.post(
    '/register',
    asyncHandler(async (req, res) => {
    const email = String(req.body?.email ?? '').trim().toLowerCase();
    const password = String(req.body?.password ?? '');
    const fullName = String(req.body?.fullName ?? '').trim();
    if (!EMAIL_RE.test(email)) return res.status(400).json({ error: 'Adresse e-mail invalide.' });
    if (password.length < 8)
      return res.status(400).json({ error: 'Le mot de passe doit contenir au moins 8 caractères.' });
    if (fullName.length < 2) return res.status(400).json({ error: 'Le nom est obligatoire.' });
    if (await repo.findUserByEmail(email))
      return res.status(409).json({ error: 'Un compte existe déjà avec cette adresse.' });

    const role = config.adminEmails.includes(email) ? 'admin' : 'student';
    const user = await repo.createUser({
      email,
      passwordHash: await bcrypt.hash(password, 10),
      fullName,
      role,
    });
    return res.status(201).json({ token: sign(user), user: publicUser(user) });
    }),
  );

  router.post(
    '/login',
    asyncHandler(async (req, res) => {
    const email = String(req.body?.email ?? '').trim().toLowerCase();
    const password = String(req.body?.password ?? '');
    const user = await repo.findUserByEmail(email);
    if (!user || !(await bcrypt.compare(password, user.password_hash))) {
      return res.status(401).json({ error: 'E-mail ou mot de passe incorrect.' });
    }
    return res.json({ token: sign(user), user: publicUser(user) });
    }),
  );

  router.get(
    '/me',
    auth,
    asyncHandler(async (req, res) => {
    const user = await repo.findUserById(req.user.id);
    if (!user) return res.status(404).json({ error: 'Utilisateur introuvable.' });
    return res.json({ user: publicUser(user) });
    }),
  );

  return router;
};
