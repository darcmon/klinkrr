<script setup lang="ts">
import { computed } from 'vue';
import type { CurrentUser, SignInMethod } from '../../types/user';

import SettingsSection from './SettingsSection.vue';

const props = defineProps<{ user: CurrentUser }>();

const METHOD_LABELS: Record<SignInMethod, string> = {
  microsoft: 'Microsoft',
  google: 'Google',
};

const methods = computed(() =>
  props.user.sign_in_methods.map((method) => METHOD_LABELS[method]),
);
</script>

<template>
  <SettingsSection id="sign-in" title="Sign-in">
    <div class="read-only">
      <span class="read-only-label">Signs in with</span>
      <span>{{ methods.length ? methods.join(', ') : 'Not set up yet' }}</span>
    </div>
  </SettingsSection>
</template>

<style scoped>
.read-only {
  display: grid;
  gap: var(--space-1);
  overflow-wrap: anywhere;
}

.read-only-label {
  font-weight: var(--weight-medium);
}
</style>
