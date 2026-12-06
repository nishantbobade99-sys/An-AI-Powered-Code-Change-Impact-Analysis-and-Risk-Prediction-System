import { loginUser } from '../services/authClient';
export function useAuth() { return loginUser('a@b.com'); }
