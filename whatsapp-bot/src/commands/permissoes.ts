import type { ComandoExecutarDto } from '../dto/comandos.dto.js';
import { ENV } from '../config/env.js';
import { resolverNumero } from '../core/identidade.js';
import axios from 'axios';

// Whitelist fixa — cresce conforme novas features forem adicionadas (isso É o
// "escalável pra N features": sem isso, um typo do admin criaria uma linha de
// config "fantasma" por feature inexistente, sem erro nenhum).
const FEATURES_VALIDAS = new Set(['gerar-video']);

export default {
    name: '/permissoes',
    description:
        'Configura cota diária de uso por feature (admin): /permissoes <feature> [@menção] -set <quantidade>',

    execute: async (dto: ComandoExecutarDto) => {
        const { sock, msg, usuarioJid, conteudo, ehAdmin } = dto;

        const reagir = (text: string) =>
            sock.sendMessage(usuarioJid, { react: { text, key: msg.key } });

        if (!ehAdmin) {
            await reagir('❌');
            return await sock.sendMessage(usuarioJid, {
                text: 'Só o admin mexe nas permissões 😤',
            });
        }

        const mencaoLid = msg.message?.extendedTextMessage?.contextInfo?.mentionedJid?.[0];

        // A menção aparece no texto como @<dígitos>; tiramos esse token pra sobrar
        // só <feature> e -set <n>, em qualquer ordem que a menção tenha vindo.
        const semMencao = conteudo.replace(/@\d+/g, ' ').replace(/\s+/g, ' ').trim();
        const partes = semMencao.split(' ').filter(Boolean);
        const setIndex = partes.findIndex((p) => p === '-set');

        if (setIndex === -1 || setIndex === partes.length - 1) {
            await reagir('❌');
            return await sock.sendMessage(usuarioJid, {
                text:
                    'Formato: /permissoes <feature> [@menção] -set <quantidade>\n' +
                    'Ex: /permissoes gerar-video -set 5',
            });
        }

        const feature = partes.slice(0, setIndex).join(' ');
        const valorBruto = partes[setIndex + 1] ?? '';

        if (!FEATURES_VALIDAS.has(feature)) {
            await reagir('❌');
            return await sock.sendMessage(usuarioJid, {
                text: `Feature "${feature}" não existe. Features válidas: ${[...FEATURES_VALIDAS].join(', ')}`,
            });
        }

        // Valida ANTES de parsear: `parseInt` de lixo vira NaN, que vira `null`
        // no JSON — mandaria pro agente sem erro aparente aqui.
        if (!/^\d+$/.test(valorBruto)) {
            await reagir('❌');
            return await sock.sendMessage(usuarioJid, {
                text: 'A quantidade depois de -set precisa ser um número inteiro (ex: -set 5).',
            });
        }
        const limite = parseInt(valorBruto, 10);

        // Sem @menção = muda o padrão GLOBAL da feature (numero=null); com
        // @menção = override só daquela pessoa.
        let numero: string | null = null;
        if (mencaoLid) {
            numero = await resolverNumero(sock, mencaoLid);
            if (!numero) {
                await reagir('❌');
                return await sock.sendMessage(usuarioJid, {
                    text: 'Não consegui descobrir o número dessa pessoa 😕',
                });
            }
        }

        try {
            await axios.post(
                `${ENV.AGENT_URL}/admin/permissoes`,
                { feature, numero, limite },
                { headers: { 'X-Admin-Secret': ENV.ADMIN_API_SECRET ?? '' } },
            );
        } catch (error) {
            console.error('Erro ao configurar permissão:', error);
            await reagir('❌');
            return await sock.sendMessage(usuarioJid, {
                text: 'Deu ruim ao falar com o agente 😕',
            });
        }

        await reagir('✅');
        const alvo = numero ? `pra ${numero.split('@')[0]}` : 'global';
        return await sock.sendMessage(usuarioJid, {
            text: `Beleza, limite de "${feature}" (${alvo}) agora é ${limite}/dia.`,
        });
    },
};
