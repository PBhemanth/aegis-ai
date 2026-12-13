import { afterEach, describe, expect, it, vi } from 'vitest';
import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { PrivateGate } from '../PrivateGate';

vi.mock('../App', () => ({ default: () => <div>Private Aegis dashboard</div> }));
afterEach(() => vi.unstubAllGlobals());

describe('private access', () => {
  it('requires a sign-in before showing the dashboard and signs out', async () => {
    const fetchMock = vi.fn((url: string) => Promise.resolve(new Response(JSON.stringify(
      url.endsWith('/status') ? {configured:true, signed_in:false} : {signed_in:url.endsWith('/login')}
    ), {status:200})));
    vi.stubGlobal('fetch', fetchMock);
    render(<PrivateGate />);
    const password = await screen.findByLabelText('Password');
    expect(screen.queryByText('Private Aegis dashboard')).not.toBeInTheDocument();
    fireEvent.change(password, {target:{value:'example-password'}});
    fireEvent.click(screen.getByRole('button', {name:'Sign in'}));
    expect(await screen.findByText('Private Aegis dashboard')).toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', {name:'Sign out'}));
    await waitFor(() => expect(screen.getByLabelText('Password')).toBeInTheDocument());
  });
});
