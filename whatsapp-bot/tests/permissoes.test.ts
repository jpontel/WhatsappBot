import { describe, it, expect, vi, beforeEach } from 'vitest';

vi.mock('axios', () => {
    const post = vi.fn();
    return { default: { post }, post };
});

vi.mock('../src/config/env.js', () => ({
    ENV: { AGENT_URL: 'http://test-agent:8000', ADMIN_API_SECRET: 'segredo-teste' },
}));

const resolverNumero = vi.fn();
vi.mock('../src/core/identidade.js', () => ({
    resolverNumero: (...args: unknown[]) => resolverNumero(...args),
}));

import axios from 'axios';
import permissoes from '../src/commands/permissoes.js';

function mockSock() {
    return { sendMessage: vi.fn().mockResolvedValue(undefined) } as any;
}

function dto(opts: { conteudo: string; ehAdmin?: boolean; mentionedJid?: string }) {
    const sock = mockSock();
    const key = { id: 'm1', remoteJid: '5511@s.whatsapp.net', fromMe: false };
    const message = opts.mentionedJid
        ? {
              extendedTextMessage: {
                  text: `/permissoes ${opts.conteudo}`,
                  contextInfo: { mentionedJid: [opts.mentionedJid] },
              },
          }
        : { conversation: `/permissoes ${opts.conteudo}` };
    return {
        sock,
        msg: { key, message } as any,
        usuarioJid: '5511@s.whatsapp.net',
        conteudo: opts.conteudo,
        ehAdmin: opts.ehAdmin ?? true,
    };
}

function textosEnviados(sock: ReturnType<typeof mockSock>): string[] {
    return (sock.sendMessage as any).mock.calls
        .map((c: any[]) => c[1]?.text)
        .filter((t: unknown): t is string => typeof t === 'string');
}

function reacoes(sock: ReturnType<typeof mockSock>): string[] {
    return (sock.sendMessage as any).mock.calls
        .map((c: any[]) => c[1]?.react?.text)
        .filter((t: unknown): t is string => typeof t === 'string');
}

beforeEach(() => {
    vi.clearAllMocks();
    (axios.post as any).mockResolvedValue({ data: { status: 'ok' } });
});

describe('/permissoes', () => {
    it('recusa quem não é admin', async () => {
        const { sock, ...resto } = dto({ conteudo: 'gerar-video -set 5', ehAdmin: false });
        await permissoes.execute({ sock, ...resto } as any);

        expect(reacoes(sock)).toContain('❌');
        expect(axios.post).not.toHaveBeenCalled();
    });

    it('recusa sem "-set" no comando', async () => {
        const { sock, ...resto } = dto({ conteudo: 'gerar-video' });
        await permissoes.execute({ sock, ...resto } as any);

        expect(reacoes(sock)).toContain('❌');
        expect(axios.post).not.toHaveBeenCalled();
    });

    it('recusa "-set" sem valor', async () => {
        const { sock, ...resto } = dto({ conteudo: 'gerar-video -set' });
        await permissoes.execute({ sock, ...resto } as any);

        expect(reacoes(sock)).toContain('❌');
        expect(axios.post).not.toHaveBeenCalled();
    });

    it('recusa valor não-numérico depois de "-set"', async () => {
        const { sock, ...resto } = dto({ conteudo: 'gerar-video -set abc' });
        await permissoes.execute({ sock, ...resto } as any);

        expect(reacoes(sock)).toContain('❌');
        expect(axios.post).not.toHaveBeenCalled();
    });

    it('recusa feature fora da whitelist', async () => {
        const { sock, ...resto } = dto({ conteudo: 'feature-inexistente -set 5' });
        await permissoes.execute({ sock, ...resto } as any);

        expect(reacoes(sock)).toContain('❌');
        expect(axios.post).not.toHaveBeenCalled();
        expect(textosEnviados(sock).some((t) => t.includes('gerar-video'))).toBe(true);
    });

    it('configura o padrão GLOBAL quando não há @menção', async () => {
        const { sock, ...resto } = dto({ conteudo: 'gerar-video -set 5' });
        await permissoes.execute({ sock, ...resto } as any);

        expect(axios.post).toHaveBeenCalledWith(
            'http://test-agent:8000/admin/permissoes',
            { feature: 'gerar-video', numero: null, limite: 5 },
            expect.objectContaining({ headers: { 'X-Admin-Secret': 'segredo-teste' } }),
        );
        expect(reacoes(sock)).toContain('✅');
    });

    it('configura o limite de UMA pessoa quando há @menção', async () => {
        resolverNumero.mockResolvedValue('5541999999999@s.whatsapp.net');
        const { sock, ...resto } = dto({
            conteudo: 'gerar-video -set 10',
            mentionedJid: '123456@lid',
        });
        await permissoes.execute({ sock, ...resto } as any);

        expect(resolverNumero).toHaveBeenCalledWith(sock, '123456@lid');
        expect(axios.post).toHaveBeenCalledWith(
            'http://test-agent:8000/admin/permissoes',
            { feature: 'gerar-video', numero: '5541999999999@s.whatsapp.net', limite: 10 },
            expect.anything(),
        );
        expect(reacoes(sock)).toContain('✅');
    });

    it('recusa se não conseguir resolver o número da pessoa mencionada', async () => {
        resolverNumero.mockResolvedValue(null);
        const { sock, ...resto } = dto({
            conteudo: 'gerar-video -set 10',
            mentionedJid: '123456@lid',
        });
        await permissoes.execute({ sock, ...resto } as any);

        expect(reacoes(sock)).toContain('❌');
        expect(axios.post).not.toHaveBeenCalled();
    });

    it('reage com erro se a chamada ao agente falhar', async () => {
        (axios.post as any).mockRejectedValue(new Error('rede caiu'));
        const { sock, ...resto } = dto({ conteudo: 'gerar-video -set 5' });
        await permissoes.execute({ sock, ...resto } as any);

        expect(reacoes(sock)).toContain('❌');
    });
});
