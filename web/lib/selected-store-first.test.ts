import { expect, it } from 'vitest';
import { selectedStoreFirst } from './store-context';
it('defaults a form to the shared selected store without changing its allowed targets or source order', () => {
  const stores = [{ id: 'first' }, { id: 'second' }, { id: 'third' }];
  expect(selectedStoreFirst(stores, 'second').map((store) => store.id)).toEqual(['second', 'first', 'third']);
  expect(stores.map((store) => store.id)).toEqual(['first', 'second', 'third']);
  expect(selectedStoreFirst(stores, null)).toBe(stores);
  expect(selectedStoreFirst([], 'second')).toEqual([]);
});
