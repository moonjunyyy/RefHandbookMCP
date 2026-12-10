// The tabs of the MCP app's pages (the graph, the approvals, the sandbox's files, the agents), one list for
// every page that shows them, in the menu's order (deploy/site.toml, app refhandbook).

import { n_, t } from '../lib/i18n';

const AGENT_TABS = [{ href: '/handbook', label: n_('지식 그래프') }, { href: '/approvals', label: n_('승인') },
  { href: '/agents/files', label: n_('파일') }, { href: '/agents/', label: n_('실행') }, { href: '/agents/presets', label: n_('프리셋') },
  { href: '/agents/keys', label: n_('API 키') }];

/** The tabs, their labels in the page's language. */
export const agentTabs = () => AGENT_TABS.map(x => ({ href: x.href, label: t(x.label) }));
