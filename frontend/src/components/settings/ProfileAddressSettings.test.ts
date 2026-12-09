import { expect, it, vi } from 'vitest';
import { mount } from '@vue/test-utils';
import ProfileAddressSettings from './ProfileAddressSettings.vue';
import type { CurrentUser } from '../../types/user';

vi.mock('../../api/client', () => ({ API_URL: 'https://klinkrr.test' }));

const user: CurrentUser = {
  id: 'user-1', email: 'a@example.com', display_name: 'Alex', avatar_url: null, profile_slug: 'alex',
  organization: null, role: null, permissions: [], memberships: [], sign_in_methods: [],
};

it('shows the username read-only, with no form', () => {
  const wrapper = mount(ProfileAddressSettings, { props: { user } });
  try {
    expect(wrapper.text()).toContain('klinkrr.test/@alex');
    expect(wrapper.find('form').exists()).toBe(false);
  } finally {
    wrapper.unmount();
  }
});
