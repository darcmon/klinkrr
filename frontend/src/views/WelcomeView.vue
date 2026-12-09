<script setup lang="ts">
import { computed, ref, watch } from 'vue';
import { useRouter } from 'vue-router';
import api from '../api/client';
import { useAuth } from '../composables/useAuth';
import { useCurrentUser } from '../composables/useCurrentUser';
import { publicUrlLabel } from '../utils/location';

import AuthLayout from '../components/AuthLayout.vue';
import BaseButton from '../components/BaseButton.vue';
import BaseField from '../components/BaseField.vue';
import StateMessage from '../components/StateMessage.vue';

const router = useRouter();
const { logout } = useAuth();
const { refresh } = useCurrentUser();

const username = ref('');
const acknowledged = ref(false);
const saving = ref(false);
const error = ref('');

// Permanence is acknowledged for one exact address; editing it asks again.
watch(username, () => {
  acknowledged.value = false;
});

const address = computed(() => publicUrlLabel(`/@${username.value || 'username'}`));

async function claim() {
  if (saving.value) return;

  saving.value = true;
  error.value = '';

  try {
    const result = await api.post('/admin/me/profile-slug', { profile_slug: username.value });
    if (result === undefined) return;

    await refresh();
    await router.replace('/dashboard');
  } catch (e) {
    // The input keeps its value, so the person can fix it and retry.
    error.value = e instanceof Error ? e.message : 'Failed to claim username';
  } finally {
    saving.value = false;
  }
}

async function signOut() {
  await router.replace('/login');
  logout();
}
</script>

<template>
  <AuthLayout labelled-by="welcome-title">
    <header>
      <h1 id="welcome-title">Choose your username</h1>
      <p class="text-muted">Your personal links will live under {{ address }}.</p>
    </header>

    <form class="claim-form" :aria-busy="saving" @submit.prevent="claim">
      <BaseField
        id="username"
        label="Username"
        :hint="`Lowercase letters, numbers and hyphens. A link will look like ${address}/menu.`"
        v-slot="{ id, describedBy }"
      >
        <input
          :id="id"
          v-model.trim="username"
          :aria-describedby="describedBy"
          class="form-control"
          maxlength="100"
          pattern="[a-z0-9-]+"
          required
          autocapitalize="none"
          spellcheck="false"
          :disabled="saving"
        />
      </BaseField>

      <p class="text-small">
        <strong>Your username can never be changed.</strong>
        Your links and printed QR codes will keep using it.
      </p>

      <div class="checkbox-field">
        <input id="username-ack" v-model="acknowledged" type="checkbox" required :disabled="saving" />
        <label for="username-ack">I understand that {{ address }} can never be changed.</label>
      </div>

      <StateMessage v-if="error" tone="error" :message="error" />

      <BaseButton type="submit" :disabled="saving">
        {{ saving ? 'Claiming…' : 'Claim username & continue' }}
      </BaseButton>
    </form>

    <BaseButton variant="secondary" :disabled="saving" @click="signOut">Sign out</BaseButton>
  </AuthLayout>
</template>

<style scoped>
header p {
  margin: 0;
}

.claim-form {
  display: grid;
  gap: var(--space-4);
}

.checkbox-field {
  display: grid;
  grid-template-columns: auto minmax(0, 1fr);
  gap: var(--space-3);
  align-items: center;
}

/* A 44px target without enlarging the visible box. */
.checkbox-field input {
  width: 20px;
  height: 20px;
  margin: 12px 0;
  accent-color: var(--color-primary);
}
</style>
