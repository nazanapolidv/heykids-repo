import { tokenStore } from '@/shared/api/tokenStore';
import { fakeResponse, installFetch } from '@/shared/testing/http';

import { familiesDirectory } from '../familiesDirectory';

beforeEach(() => {
  tokenStore.set('access');
});

describe('familiesDirectory.listAllChildren', () => {
  it('junta los hijos de todas las familias, sin repetir y sin la fecha de nacimiento', async () => {
    installFetch((url) => {
      if (url.endsWith('/v1/families/')) {
        return fakeResponse(200, [
          { id: 'f1', name: 'Familia 1', status: 'ACTIVE' },
          { id: 'f2', name: 'Familia 2', status: 'ACTIVE' },
        ]);
      }
      if (url.endsWith('/v1/families/f1/children/')) {
        return fakeResponse(200, [{ id: 'k1', alias: 'kid1', user_type: 'CHILD', birth_date: '2016-01-01' }]);
      }
      return fakeResponse(200, [
        { id: 'k2', alias: 'kid2', user_type: 'CHILD', birth_date: '2017-01-01' },
        { id: 'k1', alias: 'kid1', user_type: 'CHILD', birth_date: '2016-01-01' },
      ]);
    });

    const children = await familiesDirectory.listAllChildren();

    expect(children).toEqual([
      { id: 'k1', alias: 'kid1' },
      { id: 'k2', alias: 'kid2' },
    ]);
  });

  it('sin familias no pide hijos', async () => {
    const fetchMock = installFetch(() => fakeResponse(200, []));

    expect(await familiesDirectory.listAllChildren()).toEqual([]);
    expect(fetchMock).toHaveBeenCalledTimes(1);
  });
});
