import { expect, it } from 'vitest';
import { firstRunRedirect } from './index';
import type { CurrentUser } from '../types/user';

const user = (profile_slug: string | null) => ({ profile_slug }) as CurrentUser;

it('keeps an account without a username on the first-run screen until it claims one', () => {
  expect(firstRunRedirect('upload', user(null))).toEqual({ name: 'welcome' });
  expect(firstRunRedirect('welcome', user(null))).toBeUndefined();
  expect(firstRunRedirect('welcome', user('alex'))).toEqual({ name: 'dashboard' });
  expect(firstRunRedirect('upload', user('alex'))).toBeUndefined();
  expect(firstRunRedirect('upload', null)).toBeUndefined(); // user not loaded
});
