<script setup lang="ts">
import { publicUrlLabel } from '../../utils/location';
import type { CurrentUser } from '../../types/user';

import SettingsSection from './SettingsSection.vue';

defineProps<{ user: CurrentUser }>();
</script>

<template>
  <SettingsSection id="username" title="Username">
    <div v-if="user.profile_slug" class="read-only">
      <span class="text-mono">{{ publicUrlLabel(`/@${user.profile_slug}`) }}</span>
      <span class="text-muted text-small">
        Permanent. Your personal locations live under this address.
      </span>
    </div>
  </SettingsSection>
</template>

<style scoped>
.read-only {
  display: grid;
  gap: var(--space-1);
  overflow-wrap: anywhere;
}
</style>
