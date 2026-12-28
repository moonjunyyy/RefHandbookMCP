import { t } from '../i18n/refhandbook';

/** The handbook's pages, one reading each: the drawing and the tree (pages/graph.ts, pages/tree.ts). */
export const handbookTabs = (): { href: string; label: string }[] =>
  [{ href: '/handbook', label: t('그래프') }, { href: '/handbook/tree', label: t('트리') }];
