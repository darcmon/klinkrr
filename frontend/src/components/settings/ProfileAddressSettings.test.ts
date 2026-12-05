import { afterEach, expect, it, vi } from 'vitest';
import { flushPromises, mount } from '@vue/test-utils';
import ProfileAddressSettings from './ProfileAddressSettings.vue';
import type { CurrentUser } from '../../types/user';

const post = vi.hoisted(() => vi.fn());
const refresh = vi.hoisted(() => vi.fn());
vi.mock('../../api/client', () => ({
  default: { post },
  API_URL: 'https://klinkrr.test',
}));
vi.mock('../../composables/useLeaveGuard', () => ({ useLeaveGuard: vi.fn() }));
vi.mock('../../composables/useCurrentUser', () => ({
  useCurrentUser: () => ({ refresh }),
}));
afterEach(() => vi.clearAllMocks());

const user: CurrentUser = {
  id: 'user-1', email: 'a@example.com', display_name: 'Alex', avatar_url: null, profile_slug: null,
  organization: null, role: null, permissions: [], memberships: [], sign_in_methods: [],
};

it('asks again after the address changes and claims the acknowledged address', async () => {
  post.mockResolvedValue({});
  const wrapper = mount(ProfileAddressSettings, { props: { user } });
  try {
    const address = wrapper.get('#profile-slug');
    const acknowledgment = wrapper.get<HTMLInputElement>('#profile-slug-ack');

    await address.setValue('alex');
    await acknowledgment.setValue(true);
    await address.setValue('alex-ngo');
    expect(acknowledgment.element.checked).toBe(false);
    expect(wrapper.text()).toContain('klinkrr.test/@alex-ngo can never be changed');

    await acknowledgment.setValue(true);
    await wrapper.get('form').trigger('submit');
    await flushPromises();
    expect(post).toHaveBeenCalledExactlyOnceWith('/admin/me/profile-slug', {
      profile_slug: 'alex-ngo',
    });
    expect(refresh).toHaveBeenCalledOnce();
  } finally {
    wrapper.unmount();
  }
});

it('shows a claimed address read-only, with no form', () => {
  const wrapper = mount(ProfileAddressSettings, {
    props: { user: { ...user, profile_slug: 'alex' } },
  });
  try {
    expect(wrapper.text()).toContain('klinkrr.test/@alex');
    expect(wrapper.find('form').exists()).toBe(false);
  } finally {
    wrapper.unmount();
  }
});
