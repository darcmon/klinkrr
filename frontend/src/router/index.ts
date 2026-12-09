import {
  createRouter,
  createWebHistory,
  type RouteLocationRaw,
  type RouteRecordRaw,
} from 'vue-router';
import { useCurrentUser } from '../composables/useCurrentUser';
import type { CurrentUser } from '../types/user';
import LoginView from '../views/LoginView.vue';
import AuthCallbackView from '../views/AuthCallbackView.vue';
import DashboardView from '../views/DashboardView.vue';
import LocationsView from '../views/LocationsView.vue';
import ArchiveView from '../views/ArchiveView.vue';
import UploadView from '../views/UploadView.vue';
import SettingsView from '../views/SettingsView.vue';
import WelcomeView from '../views/WelcomeView.vue';

const routes: RouteRecordRaw[] = [
  {
    path: '/login',
    name: 'login',
    component: LoginView,
    meta: { public: true },
  },
  {
    path: '/auth/callback',
    name: 'auth-callback',
    component: AuthCallbackView,
    meta: { public: true },
  },
  { path: '/dashboard', name: 'dashboard', component: DashboardView },
  { path: '/locations', name: 'locations', component: LocationsView },
  {
    path: '/locations/:slug/archive',
    name: 'archive',
    component: ArchiveView,
    props: true,
  },
  { path: '/upload', name: 'upload', component: UploadView },
  { path: '/settings', name: 'settings', component: SettingsView },
  // First run: signed in, but shown without the app header (`bare`).
  { path: '/welcome', name: 'welcome', component: WelcomeView, meta: { bare: true } },
  { path: '/', redirect: '/dashboard' },
];

const router = createRouter({
  history: createWebHistory(),
  routes,
});

/** Where a signed-in person must go instead, or undefined to continue. */
export function firstRunRedirect(
  routeName: unknown,
  user: CurrentUser | null,
): RouteLocationRaw | undefined {
  if (!user) return undefined;
  if (!user.profile_slug && routeName !== 'welcome') return { name: 'welcome' };
  if (user.profile_slug && routeName === 'welcome') return { name: 'dashboard' };
  return undefined;
}

router.beforeEach(async (to) => {
  const token = localStorage.getItem('token');
  if (!to.meta.public && !token) {
    return { name: 'login' };
  }
  if (to.meta.public) return;

  // If /admin/me fails, let the page load and show its own error.
  const user = await useCurrentUser().load().catch(() => null);
  return firstRunRedirect(to.name, user);
});

export default router;
