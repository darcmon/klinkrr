<script setup lang="ts">
import { API_URL } from '../api/client';
import AuthLayout from '../components/AuthLayout.vue';

const error = new URLSearchParams(window.location.search).get('error');
</script>

<template>
  <AuthLayout labelled-by="login-title">
    <header>
      <h1 id="login-title">Sign in to Admin</h1>
      <p class="text-muted">
        Manage your locations, submissions, and published content.
      </p>
    </header>

    <p v-if="error === 'unauthorized'" class="login-error" role="alert">
      Your account isn't authorized. Contact your administrator.
    </p>
    <p v-else-if="error === 'link_required'" class="login-error" role="alert">
      An account with this email already exists. Sign in with the provider you
      used before.
    </p>
    <p v-else-if="error === 'unverified_email'" class="login-error" role="alert">
      We couldn't confirm this email address belongs to you, so we can't create
      an account with it. Try signing in with a different account.
    </p>
    <p v-else-if="error === 'provider'" class="login-error" role="alert">
      Sign-in failed. Please try again.
    </p>
    <p v-else-if="error === 'rate_limited'" class="login-error" role="alert">
      Too many sign-in attempts. Wait a minute, then try again.
    </p>

    <div class="sso-options">
      <a :href="`${API_URL}/admin/auth/microsoft`" class="sso-link">
        Sign in with Microsoft
      </a>
      <a :href="`${API_URL}/admin/auth/google`" class="sso-link">
        Sign in with Google
      </a>
    </div>
  </AuthLayout>
</template>

<style scoped>
header p {
  margin: 0;
}

.sso-options {
  display: grid;
  gap: var(--space-3);
}

.sso-link {
  display: flex;
  align-items: center;
  justify-content: center;
  min-height: 44px;
  padding: var(--space-3) var(--space-4);
  border: 1px solid var(--color-border);
  border-radius: var(--radius-medium);
  color: var(--color-text);
  background-color: var(--color-surface);
  text-align: center;
  text-decoration: none;
  font-weight: var(--weight-semibold);
}

.sso-link:hover {
  background-color: var(--color-surface-muted);
}

.login-error {
  margin: 0;
  padding: var(--space-3);
  border-radius: var(--radius-small);
  background-color: var(--color-rejected-bg);
  color: var(--color-rejected-text);
  overflow-wrap: anywhere;
}
</style>
