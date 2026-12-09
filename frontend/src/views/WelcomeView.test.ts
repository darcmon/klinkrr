import { afterEach, expect, it, vi } from 'vitest';
import { flushPromises, mount } from '@vue/test-utils';
import WelcomeView from './WelcomeView.vue';

const post = vi.hoisted(() => vi.fn());
const refresh = vi.hoisted(() => vi.fn());
const replace = vi.hoisted(() => vi.fn());
vi.mock('../api/client', () => ({ default: { post }, API_URL: 'https://klinkrr.test' }));
vi.mock('../composables/useCurrentUser', () => ({ useCurrentUser: () => ({ refresh }) }));
vi.mock('../composables/useAuth', () => ({ useAuth: () => ({ logout: vi.fn() }) }));
vi.mock('vue-router', () => ({ useRouter: () => ({ replace }) }));
afterEach(() => vi.clearAllMocks());

async function claim(wrapper: ReturnType<typeof mount>, username: string) {
  await wrapper.get('#username').setValue(username);
  await wrapper.get('#username-ack').setValue(true);
  await wrapper.get('form').trigger('submit');
  await flushPromises();
}

it('asks again after the username changes, then claims it and opens the Dashboard', async () => {
  post.mockResolvedValue({});
  const wrapper = mount(WelcomeView);
  try {
    const ack = wrapper.get<HTMLInputElement>('#username-ack');
    await wrapper.get('#username').setValue('alex');
    await ack.setValue(true);
    await wrapper.get('#username').setValue('alex-ngo');
    expect(ack.element.checked).toBe(false);
    expect(wrapper.text()).toContain('klinkrr.test/@alex-ngo can never be changed');

    await claim(wrapper, 'alex-ngo');
    expect(post).toHaveBeenCalledExactlyOnceWith('/admin/me/profile-slug', { profile_slug: 'alex-ngo' });
    expect(refresh).toHaveBeenCalledOnce();
    expect(replace).toHaveBeenCalledWith('/dashboard');
  } finally {
    wrapper.unmount();
  }
});

it('keeps the username and stays put when the claim fails', async () => {
  post.mockRejectedValue(new Error('That username is taken.'));
  const wrapper = mount(WelcomeView);
  try {
    await claim(wrapper, 'alex');
    expect(wrapper.text()).toContain('That username is taken.');
    expect(wrapper.get<HTMLInputElement>('#username').element.value).toBe('alex');
    expect(replace).not.toHaveBeenCalled();
  } finally {
    wrapper.unmount();
  }
});
