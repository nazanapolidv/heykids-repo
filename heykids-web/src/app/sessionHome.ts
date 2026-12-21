import type { AccountType, AuthUser } from '../shared/types/user';

// A dónde va cada tipo de cuenta al entrar: el tutor a su panel, el chico a
// sus chats. Lo usan las guardas de rutas y la landing ("Ir al panel").
const HOME_BY_ACCOUNT: Record<AccountType, string> = {
  ADULT: '/dashboard',
  CHILD: '/chico',
};

export function homePathFor(user: Pick<AuthUser, 'user_type'>): string {
  return HOME_BY_ACCOUNT[user.user_type];
}
