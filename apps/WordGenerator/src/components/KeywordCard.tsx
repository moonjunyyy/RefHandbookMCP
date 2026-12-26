import React from 'react';
import { KeywordItem, WordPartType } from '../types';
import { WORD_PARTS, keysOf } from '../data/labels';

interface KeywordCardProps {
  keyword: KeywordItem;
  onToggleLock: (id: string) => void;
  onReroll: (keyword: KeywordItem) => void;
  onRemove: (id: string) => void;
}

export const KeywordCard: React.FC<KeywordCardProps> = ({ keyword, onToggleLock, onReroll, onRemove }) => {
  const parts = keyword.components && (keysOf(WORD_PARTS) as WordPartType[]).filter(p => keyword.components![p]);
  return (
    <li className={`wg-card${keyword.isLocked ? ' locked' : ''}`}>
      <span className="muted small">{keyword.categoryKo}</span>
      <h3 className="wg-serif">{keyword.korean}</h3>
      <p className="muted small">
        {parts ? parts.map(p => `${WORD_PARTS[p].short} ${keyword.components![p]}`).join(' · ') : keyword.descriptionKo}
      </p>
      <p className="wg-tools">
        <button type="button" className="link" aria-pressed={!!keyword.isLocked} title="다시 뽑아도 남깁니다"
                onClick={() => onToggleLock(keyword.id)}>{keyword.isLocked ? '고정됨' : '고정'}</button>
        <button type="button" className="link" onClick={() => onReroll(keyword)}>바꾸기</button>
        <button type="button" className="link" onClick={() => onRemove(keyword.id)}>빼기</button>
      </p>
    </li>
  );
};
