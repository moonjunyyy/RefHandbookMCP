import React from 'react';
import { SavedKeywordSet } from '../types';
import { formatKeywords } from '../utils/generator';
import { GENRE_NAMES } from '../data/labels';

interface SavedSetsProps {
  sets: SavedKeywordSet[];
  onRestore: (set: SavedKeywordSet) => void;
  onDelete: (set: SavedKeywordSet) => void;
  onCopy: (text: string) => void;
  onBack: () => void;
}

const when = (ms: number) => new Date(ms).toLocaleString('ko-KR', { year: 'numeric', month: 'long', day: 'numeric', hour: '2-digit', minute: '2-digit' });

export const SavedSets: React.FC<SavedSetsProps> = ({ sets, onRestore, onDelete, onCopy, onBack }) => (
  <section className="card section">
    {sets.length === 0 && (
      <>
        <p className="empty muted">아직 저장한 세트가 없습니다. 마음에 드는 조합을 보관함에 저장하면 여기에 모입니다.</p>
        <p className="actions"><button type="button" onClick={onBack}>키워드 뽑으러 가기</button></p>
      </>
    )}
    {sets.map(set => {
      const text = formatKeywords(set.keywords, 'comma');
      return (
        <div key={set.id} className="item">
          <div className="item-head">
            <b>{set.title}</b>
            {set.genre && set.genre !== 'all' && <span className="tag">{GENRE_NAMES[set.genre]}</span>}
            <span className="muted small">{when(set.createdAt)}</span>
          </div>
          <p className="wg-serif">{text}</p>
          <p className="actions">
            <button type="button" className="secondary" onClick={() => onRestore(set)}>불러오기</button>
            <button type="button" className="secondary" onClick={() => onCopy(text)}>복사</button>
            <button type="button" className="link" onClick={() => onDelete(set)}>지우기</button>
          </p>
        </div>
      );
    })}
  </section>
);
