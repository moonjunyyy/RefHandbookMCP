// English, by part of the site (each file: { korean: english }), merged.

import { ACCOUNT } from './account';
import { AGENTS } from './agents';
import { APPROVALS } from './approvals';
import { BOARD } from './board';
import { CHAT } from './chat';
import { FILES } from './files';
import { GRAPH } from './graph';
import { PROJECTS } from './projects';
import { SANDBOX } from './sandbox';
import { SITE } from './site';
import { TODO } from './todo';

export const EN: Record<string, string> = { ...SITE, ...ACCOUNT, ...AGENTS, ...PROJECTS, ...BOARD, ...GRAPH, ...FILES, ...APPROVALS, ...SANDBOX, ...TODO, ...CHAT };
