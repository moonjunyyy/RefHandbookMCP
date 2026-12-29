// What the mock site (web/e2e/mock.js) has of the account service (portal/app.py): the tester, an administrator, and those they see.
const { json } = require('../../../web/e2e/serve');

const ME = { uid: 'tester', display_name: '테스터', mail: 'tester@example.org', uid_number: 10001, gid_number: 10001, home: '/home/tester',
             groups: ['admin', 'tester', 'user'], login_shell: '/bin/zsh' };
const USERS = [{ uid: 'tester', display_name: '테스터', name: '테스터', mail: 'tester@example.org', groups: ['admin', 'tester', 'user'], disabled: false, complete: true },
               { uid: 'bob', display_name: '밥', name: '밥', mail: 'bob@example.org', groups: ['bob', 'user', 'lab'], disabled: false, complete: true },
               { uid: 'alice', display_name: '앨리스', name: '앨리스', mail: 'alice.long-address@example.org', groups: ['alice', 'user'], disabled: false, complete: false },
               { uid: 'dave', display_name: '', name: '데이브', mail: 'dave@example.org', groups: ['dave'], disabled: true, complete: true },
               { uid: 'erin', display_name: '에린', name: '에린', mail: '', groups: ['erin', 'user'], disabled: false, complete: true }];
module.exports = {
  guides: ['account'],
  pages: [['/account/', 'main form'], ['/account/admin/users', 'main table'], ['/account/admin/users/new', 'main form'],
          ['/account/admin/users/bob', 'main dl'], ['/account/admin/requests', 'main .item'], ['/account/admin/invites', 'main table']],

  /** The answer to a request, or null: it is not for this service. */
  async answer(route, { req, path: p, query: q }) {
    if (p.startsWith('/account/api/v1/') && !p.startsWith('/account/api/v1/projects')) {
      const rest = p.slice('/account/api/v1'.length);
      if (rest === '/me' && req.method() === 'GET') return json(route, 200, { user: ME, roles: ['admin'], shells: ['/bin/bash', '/bin/zsh'], requests: true, invites: true,
        may: { view_users: true, create_user: true, review_requests: true, manage_invites: true } });
      if (rest === '/me' || rest === '/me/password') return json(route, 200, {});
      if (rest === '/users') return json(route, 200, USERS.filter((u) => !q.get('q') || JSON.stringify(u).includes(q.get('q'))));
      const of = /^\/users\/([a-z0-9_-]+)\/groups\/([a-z0-9_-]+)$/.exec(rest);
      if (of) {
        const u = USERS.find((x) => x.uid === of[1]);
        u.groups = req.method() === 'PUT' ? [...u.groups, of[2]] : u.groups.filter((g) => g !== of[2]);
        return json(route, 200, {});
      }
      const one = /^\/users\/([a-z0-9_-]+)$/.exec(rest);
      if (one) {
        const u = USERS.find((x) => x.uid === one[1]);
        if (!u) return json(route, 404, { error: { code: 'not_found', message: 'no such user' } });
        return json(route, 200, { user: { ...u, uid_number: 10002, gid_number: 10002, home: `/home/${u.uid}`, login_shell: '/bin/bash', failed_logins: 0 },
          may: { reset_password: true, unlock: true, set_enabled: true, delete_user: true, manage_groups: true }, addable_groups: ['admin', 'lab', 'atlas', 'press'].filter((g) => !u.groups.includes(g)) });
      }
      if (rest === '/requests') return json(route, 200, [{ id: 'r1', uid: 'carol', name: '캐롤', mail: 'carol@example.org', created: 1765000000,
        purpose: '실험실의 공유 노트와 캘린더를 쓰려고 신청합니다. 다음 학기 세미나 준비에 씁니다.' }]);
      if (rest === '/invites') return json(route, 200, [{ id: 'i1', note: '새로 온 학생에게', created_by: 'tester', created: 1765000000, expires: 1765600000 }]);
      return json(route, 404, { error: { code: 'not_found', message: 'no such api' } });
    }
    return null;
  },
};
