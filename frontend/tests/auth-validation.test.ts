import assert from 'node:assert/strict';
import test from 'node:test';
import {
  validateEmail,
  validateLogin,
  validateProfile,
  validateRegister,
} from '../src/lib/auth-validation.ts';

test('validateEmail rejects empty and malformed addresses', () => {
  assert.equal(validateEmail('   '), 'Please enter your email.');
  assert.equal(validateEmail('not-an-email'), 'Please enter a valid email address.');
  assert.equal(validateEmail(' alex@example.com '), undefined);
});

test('validateLogin accepts email or username and rejects blank/malformed values', () => {
  assert.deepEqual(validateLogin('', ''), {
    identifier: 'Please enter your email or username.',
    password: 'Please enter your password.',
  });
  assert.deepEqual(validateLogin('bad@email', 'secret'), {
    identifier: 'Please enter a valid email address.',
  });
  assert.deepEqual(validateLogin('bad user', 'secret'), {
    identifier: 'Username cannot contain spaces.',
  });
  assert.deepEqual(validateLogin('alex@example.com', 'secret'), {});
  assert.deepEqual(validateLogin('alex_user', 'secret'), {});
});

test('validateRegister enforces first name, valid email, and non-blank >=8 char password', () => {
  assert.deepEqual(validateRegister('  ', 'bad', '1234567'), {
    firstName: 'First name is required.',
    email: 'Please enter a valid email address.',
    password: 'Password must be at least 8 characters.',
  });
  assert.equal(validateRegister('Alex', 'alex@example.com', '        ').password, 'Password cannot be blank spaces.');
  assert.deepEqual(validateRegister('Alex', 'alex@example.com', 'secure123'), {});
});

test('validateProfile allows empty password and validates non-empty password with current password', () => {
  assert.deepEqual(validateProfile('Alex', ''), {});
  assert.deepEqual(validateProfile('  ', 'short', 'oldpass123'), {
    firstName: 'First name is required.',
    password: 'Password must be at least 8 characters.',
  });
  assert.deepEqual(validateProfile('Alex', 'newpass123', ''), {
    oldPassword: 'Please enter your current password.',
  });
  assert.equal(validateProfile('Alex', '        ', 'oldpass123').password, 'Password cannot be blank spaces.');
  assert.deepEqual(validateProfile('Alex', 'newpass123', 'oldpass123'), {});
});
