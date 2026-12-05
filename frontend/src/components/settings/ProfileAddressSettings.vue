<!-- ponytail: interim home for claiming the address until onboarding decides
     where it's asked (docs/onboarding.md suggests the first personal location form). -->
<script setup lang="ts">
import { computed, ref, watch } from 'vue';
import api from '../../api/client';
import { useCurrentUser } from '../../composables/useCurrentUser';
import { useLeaveGuard } from '../../composables/useLeaveGuard';
import { publicUrlLabel } from '../../utils/location';
import type { CurrentUser } from '../../types/user';

import BaseButton from '../BaseButton.vue';
import BaseField from '../BaseField.vue';
import StateMessage from '../StateMessage.vue';
import SettingsSection from './SettingsSection.vue';

const props = defineProps<{ user: CurrentUser }>();

const { refresh } = useCurrentUser();

const slug = ref('');
const acknowledged = ref(false);
const saving = ref(false);
const error = ref('');

// Permanence is acknowledged for one exact address; editing it asks again.
watch(slug, () => {
  acknowledged.value = false;
});

useLeaveGuard({
  isBusy: () => saving.value,
  busyMessage: 'Please wait for your profile address to finish saving.',
  isDirty: () => !props.user.profile_slug && slug.value !== '',
  dirtyMessage: 'Leave Settings and discard your profile address?',
});

const preview = computed(() => publicUrlLabel(`/@${slug.value || 'your-address'}`));

async function claim() {
  if (saving.value) return;

  saving.value = true;
  error.value = '';

  try {
    const result = await api.post('/admin/me/profile-slug', { profile_slug: slug.value });
    if (result === undefined) return;

    await refresh();
  } catch (e) {
    error.value = e instanceof Error ? e.message : 'Failed to save';
  } finally {
    saving.value = false;
  }
}
</script>

<template>
  <SettingsSection id="profile-address" title="Public profile address">
    <div v-if="user.profile_slug" class="read-only">
      <span class="text-mono">{{ publicUrlLabel(`/@${user.profile_slug}`) }}</span>
      <span class="text-muted text-small">
        Permanent. Your personal locations will live under this address.
      </span>
    </div>

    <form v-else class="settings-form" :aria-busy="saving" @submit.prevent="claim">
      <BaseField
        id="profile-slug"
        label="Profile address"
        :hint="`Lowercase letters, numbers and hyphens. Your links will look like ${preview}/menu.`"
        v-slot="{ id, describedBy }"
      >
        <input
          :id="id"
          v-model.trim="slug"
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
        <strong>This address can never be changed.</strong>
        Links and printed QR codes for your personal locations will keep using it.
      </p>

      <div class="checkbox-field">
        <input id="profile-slug-ack" v-model="acknowledged" type="checkbox" required :disabled="saving" />
        <label for="profile-slug-ack">I understand that {{ preview }} can never be changed.</label>
      </div>

      <StateMessage v-if="error" tone="error" :message="error" />

      <div class="form-actions">
        <BaseButton type="submit" :disabled="saving">
          {{ saving ? 'Saving…' : 'Claim address' }}
        </BaseButton>
      </div>
    </form>
  </SettingsSection>
</template>

<style scoped>
.settings-form {
  display: grid;
  gap: var(--space-4);
  max-width: 32rem;
}

.read-only {
  display: grid;
  gap: var(--space-1);
  overflow-wrap: anywhere;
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
