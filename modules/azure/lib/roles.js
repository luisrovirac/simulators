export const ROLE_KEYS = {
  "Global Administrator": "id.roleGlobalAdmin",
  Owner: "id.roleOwner",
  Contributor: "id.roleContributor",
  Reader: "id.roleReader",
  "User Access Administrator": "id.roleUserAccessAdmin",
};

export const ROLE_DESC_KEYS = {
  "Global Administrator": "id.roleDescGlobalAdmin",
  Owner: "id.roleDescOwner",
  Contributor: "id.roleDescContributor",
  Reader: "id.roleDescReader",
  "User Access Administrator": "id.roleDescUserAccessAdmin",
};

export function roleLabel(t, role) {
  return ROLE_KEYS[role] ? t(ROLE_KEYS[role]) : role;
}
