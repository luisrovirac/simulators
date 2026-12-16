"use client";

import { useMemo, useState } from "react";
import { Icon, ServiceIcon } from "@/components/Icon";
import {
  Badge,
  Breadcrumbs,
  ConfirmDialog,
  DataTable,
  EmptyState,
  Field,
  Modal,
  PageHeader,
  SearchInput,
  Tabs,
} from "@/components/Ui";
import { useI18n, useToast } from "@/app/providers";
import { useSession, canWriteArea } from "@/components/Session";
import { apiFetch, errorText, useApi } from "@/lib/client";
import { formatDateTime, formatNumber, initials } from "@/lib/format";
import { ROLE_DEFINITIONS } from "@/lib/catalog";

const ROLE_KEYS = {
  "Global Administrator": "id.roleGlobalAdmin",
  Owner: "id.roleOwner",
  Contributor: "id.roleContributor",
  Reader: "id.roleReader",
  "User Access Administrator": "id.roleUserAccessAdmin",
};

const ROLE_DESC_KEYS = {
  "Global Administrator": "id.roleDescGlobalAdmin",
  Owner: "id.roleDescOwner",
  Contributor: "id.roleDescContributor",
  Reader: "id.roleDescReader",
  "User Access Administrator": "id.roleDescUserAccessAdmin",
};

const EMPTY_USER = { displayName: "", email: "", password: "", role: "Reader" };
const EMPTY_ASSIGNMENT = { principalId: "", role: "Reader", scopeType: "subscription", scopeId: "" };

export default function UsersPage() {
  const { t, locale } = useI18n();
  const toast = useToast();
  const { user } = useSession();
  const canWrite = canWriteArea(user, "identity");

  const { data: usersData, loading: usersLoading, reload: reloadUsers } = useApi("/api/users");
  const { data: rolesData, loading: rolesLoading, reload: reloadRoles } = useApi("/api/roles");
  const { data: subsData } = useApi("/api/subscriptions");
  const { data: groupsData } = useApi("/api/resource-groups");

  const [tab, setTab] = useState("users");
  const [query, setQuery] = useState("");

  const [userEditor, setUserEditor] = useState(null);
  const [userForm, setUserForm] = useState(EMPTY_USER);
  const [userError, setUserError] = useState("");
  const [savingUser, setSavingUser] = useState(false);
  const [deletingUser, setDeletingUser] = useState(null);
  const [deleteUserLoading, setDeleteUserLoading] = useState(false);

  const [assignmentOpen, setAssignmentOpen] = useState(false);
  const [assignmentForm, setAssignmentForm] = useState(EMPTY_ASSIGNMENT);
  const [assignmentError, setAssignmentError] = useState("");
  const [savingAssignment, setSavingAssignment] = useState(false);
  const [removingAssignment, setRemovingAssignment] = useState(null);
  const [removeLoading, setRemoveLoading] = useState(false);

  const users = usersData?.items || [];
  const assignments = rolesData?.items || [];
  const subscriptions = subsData?.items || [];
  const groups = groupsData?.items || [];

  const roleLabel = (role) => (ROLE_KEYS[role] ? t(ROLE_KEYS[role]) : role);

  const filteredUsers = useMemo(() => {
    const q = query.trim().toLowerCase();
    if (!q) return users;
    return users.filter((row) => `${row.displayName} ${row.email} ${roleLabel(row.role)}`.toLowerCase().includes(q));
  }, [users, query, t]); // eslint-disable-line react-hooks/exhaustive-deps

  const filteredAssignments = useMemo(() => {
    const q = query.trim().toLowerCase();
    if (!q) return assignments;
    return assignments.filter((row) =>
      `${row.principalName} ${row.principalEmail} ${roleLabel(row.role)} ${row.scopeLabel}`.toLowerCase().includes(q)
    );
  }, [assignments, query, t]); // eslint-disable-line react-hooks/exhaustive-deps

  const stats = useMemo(
    () => ({
      users: users.length,
      admins: users.filter((row) => row.role === "Global Administrator").length,
      assignments: assignments.length,
    }),
    [users, assignments]
  );

  const scopeOptions = assignmentForm.scopeType === "subscription"
    ? subscriptions.map((entry) => ({ id: entry.id, name: entry.name }))
    : groups.map((entry) => ({ id: entry.id, name: entry.name }));

  const openCreateUser = () => {
    setUserEditor({ mode: "create" });
    setUserForm(EMPTY_USER);
    setUserError("");
  };

  const openEditUser = (item) => {
    setUserEditor({ mode: "edit", item });
    setUserForm({ displayName: item.displayName, email: item.email, password: "", role: item.role });
    setUserError("");
  };

  const submitUser = async () => {
    const displayName = userForm.displayName.trim();
    const email = userForm.email.trim();
    if (displayName.length < 2 || !/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(email)) {
      setUserError(t("errors.validation"));
      return;
    }
    if (userEditor.mode === "create" && userForm.password.length < 8) {
      setUserError(t("id.passwordHelp"));
      return;
    }
    if (userEditor.mode === "edit" && userForm.password && userForm.password.length < 8) {
      setUserError(t("id.passwordHelp"));
      return;
    }
    setSavingUser(true);
    setUserError("");
    const payload = { displayName, email, role: userForm.role };
    if (userForm.password) payload.password = userForm.password;
    try {
      if (userEditor.mode === "create") {
        await apiFetch("/api/users", { method: "POST", body: JSON.stringify(payload) });
        toast.push({ title: t("id.userCreated"), tone: "success" });
      } else {
        await apiFetch(`/api/users/${userEditor.item.id}`, { method: "PATCH", body: JSON.stringify(payload) });
        toast.push({ title: t("id.userUpdated"), tone: "success" });
      }
      setUserEditor(null);
      reloadUsers();
      reloadRoles();
    } catch (err) {
      setUserError(errorText(t, err, locale));
    } finally {
      setSavingUser(false);
    }
  };

  const confirmDeleteUser = async () => {
    if (!deletingUser) return;
    setDeleteUserLoading(true);
    try {
      await apiFetch(`/api/users/${deletingUser.id}`, { method: "DELETE" });
      toast.push({ title: t("id.userDeleted"), tone: "success" });
      setDeletingUser(null);
      reloadUsers();
      reloadRoles();
    } catch (err) {
      toast.push({ title: t("toast.error"), message: errorText(t, err, locale), tone: "error" });
    } finally {
      setDeleteUserLoading(false);
    }
  };

  const openAssignment = () => {
    setAssignmentOpen(true);
    setAssignmentForm({
      ...EMPTY_ASSIGNMENT,
      principalId: users[0]?.id || "",
      scopeId: subscriptions[0]?.id || "",
    });
    setAssignmentError("");
  };

  const submitAssignment = async () => {
    if (!assignmentForm.principalId || !assignmentForm.scopeId) {
      setAssignmentError(t("errors.validation"));
      return;
    }
    setSavingAssignment(true);
    setAssignmentError("");
    try {
      await apiFetch("/api/roles", { method: "POST", body: JSON.stringify(assignmentForm) });
      toast.push({ title: t("id.assignmentCreated"), tone: "success" });
      setAssignmentOpen(false);
      reloadRoles();
      reloadUsers();
    } catch (err) {
      setAssignmentError(errorText(t, err, locale));
    } finally {
      setSavingAssignment(false);
    }
  };

  const confirmRemoveAssignment = async () => {
    if (!removingAssignment) return;
    setRemoveLoading(true);
    try {
      await apiFetch(`/api/roles/${removingAssignment.id}`, { method: "DELETE" });
      toast.push({ title: t("id.assignmentDeleted"), tone: "success" });
      setRemovingAssignment(null);
      reloadRoles();
      reloadUsers();
    } catch (err) {
      toast.push({ title: t("toast.error"), message: errorText(t, err, locale), tone: "error" });
    } finally {
      setRemoveLoading(false);
    }
  };

  const userColumns = [
    {
      key: "displayName",
      header: t("id.userName"),
      render: (row) => (
        <div className="cell-main">
          <span className="avatar avatar-sm">{(initials(row.displayName) || "?").slice(0, 1)}</span>
          <span style={{ minWidth: 0 }}>
            <span className="cell-link">
              {row.displayName}
              {row.isSelf ? <span className="badge" style={{ marginLeft: 6 }}>{t("id.you")}</span> : null}
            </span>
            <span className="cell-sub">{row.email}</span>
          </span>
        </div>
      ),
    },
    {
      key: "role",
      header: t("id.userRole"),
      render: (row) => (
        <Badge tone={row.role === "Global Administrator" ? "purple" : row.role === "Contributor" ? "info" : "neutral"}>
          {roleLabel(row.role)}
        </Badge>
      ),
      sortValue: (row) => roleLabel(row.role),
    },
    {
      key: "assignmentCount",
      header: t("id.rolesTab"),
      align: "right",
      width: 130,
      render: (row) => formatNumber(row.assignmentCount, locale),
    },
    {
      key: "lastLogin",
      header: t("id.lastLogin"),
      render: (row) => (row.lastLogin ? formatDateTime(row.lastLogin, locale) : t("id.never")),
    },
    {
      key: "createdAt",
      header: t("common.created"),
      render: (row) => formatDateTime(row.createdAt, locale),
    },
    {
      key: "actions",
      header: "",
      sortable: false,
      width: 130,
      render: (row) => (
        <div className="row" style={{ gap: 4, justifyContent: "flex-end" }}>
          {canWrite ? (
            <>
              <button type="button" className="btn btn-sm" title={t("common.edit")} onClick={() => openEditUser(row)}>
                <Icon name="pencil" size={13} />
              </button>
              <button
                type="button"
                className="btn btn-sm btn-outline-danger"
                title={t("id.deleteUser")}
                onClick={() => setDeletingUser(row)}
                disabled={row.isSelf}
              >
                <Icon name="trash" size={13} />
              </button>
            </>
          ) : null}
        </div>
      ),
    },
  ];

  const assignmentColumns = [
    {
      key: "principalName",
      header: t("id.principal"),
      render: (row) => (
        <div className="cell-main">
          <span className="avatar avatar-sm">{(initials(row.principalName) || "?").slice(0, 1)}</span>
          <span style={{ minWidth: 0 }}>
            <span className="cell-link">{row.principalName}</span>
            <span className="cell-sub">{row.principalEmail}</span>
          </span>
        </div>
      ),
    },
    {
      key: "role",
      header: t("common.role"),
      render: (row) => <Badge tone={row.role === "Global Administrator" ? "purple" : "info"}>{roleLabel(row.role)}</Badge>,
      sortValue: (row) => roleLabel(row.role),
    },
    {
      key: "scope",
      header: t("id.scope"),
      render: (row) => {
        const [scopeType] = String(row.scope || "").split(":");
        return (
          <span>
            {row.scopeLabel || "—"}
            <span className="cell-sub">
              {scopeType === "rg" ? t("id.rgScope") : t("id.subscriptionScope")}
            </span>
          </span>
        );
      },
    },
    {
      key: "createdAt",
      header: t("common.created"),
      render: (row) => formatDateTime(row.createdAt, locale),
    },
    {
      key: "actions",
      header: "",
      sortable: false,
      width: 90,
      render: (row) => (
        <div className="row" style={{ gap: 4, justifyContent: "flex-end" }}>
          {canWrite ? (
            <button
              type="button"
              className="btn btn-sm btn-outline-danger"
              title={t("id.removeAssignment")}
              onClick={() => setRemovingAssignment(row)}
            >
              <Icon name="trash" size={13} />
            </button>
          ) : null}
        </div>
      ),
    },
  ];

  return (
    <>
      <Breadcrumbs items={[{ label: t("nav.home"), href: "/" }, { label: t("id.title") }]} />
      <div className="page">
        <PageHeader
          title={t("id.title")}
          subtitle={t("id.subtitle")}
          actions={
            canWrite ? (
              tab === "users" ? (
                <button type="button" className="btn btn-primary" onClick={openCreateUser}>
                  <Icon name="plus" size={15} />
                  {t("id.newUser")}
                </button>
              ) : (
                <button type="button" className="btn btn-primary" onClick={openAssignment}>
                  <Icon name="plus" size={15} />
                  {t("id.newAssignment")}
                </button>
              )
            ) : null
          }
        />

        <div className="grid grid-3 mb-16">
          <div className="stat-card">
            <ServiceIcon name="users" color="#0078d4" size={38} />
            <span>
              <span className="stat-label">{t("common.users")}</span>
              <div className="stat-value">{formatNumber(stats.users, locale)}</div>
              <div className="stat-note">{t("id.userDesc")}</div>
            </span>
          </div>
          <div className="stat-card">
            <ServiceIcon name="shield" color="#8764b8" size={38} />
            <span>
              <span className="stat-label">{t("id.roleGlobalAdmin")}</span>
              <div className="stat-value">{formatNumber(stats.admins, locale)}</div>
              <div className="stat-note">{t("common.admin")}</div>
            </span>
          </div>
          <div className="stat-card">
            <ServiceIcon name="key" color="#107c10" size={38} />
            <span>
              <span className="stat-label">{t("id.rolesTab")}</span>
              <div className="stat-value">{formatNumber(stats.assignments, locale)}</div>
              <div className="stat-note">{t("id.assignmentDesc")}</div>
            </span>
          </div>
        </div>

        {!canWrite ? (
          <div className="callout callout-warning mb-16">
            <span className="callout-icon">
              <Icon name="lock" size={16} />
            </span>
            <span>{t("errors.readerDenied")}</span>
          </div>
        ) : null}

        <div className="mb-16">
          <Tabs
            active={tab}
            onChange={(next) => {
              setTab(next);
              setQuery("");
            }}
            tabs={[
              { id: "users", label: t("id.usersTab"), icon: "users", badge: users.length },
              { id: "roles", label: t("id.rolesTab"), icon: "key", badge: assignments.length },
            ]}
          />
        </div>

        <div className="card">
          <div className="toolbar">
            <SearchInput value={query} onChange={setQuery} placeholder={t("common.searchPlaceholder")} />
            <span className="spacer" />
            <span className="text-small text-secondary">
              {t("common.count", { count: formatNumber(tab === "users" ? filteredUsers.length : filteredAssignments.length, locale) })}
            </span>
            <button type="button" className="btn btn-sm" onClick={tab === "users" ? reloadUsers : reloadRoles}>
              <Icon name="refresh" size={13} />
              {t("common.refresh")}
            </button>
          </div>

          {tab === "users" ? (
            <DataTable
              columns={userColumns}
              rows={filteredUsers}
              rowKey={(row) => row.id}
              loading={usersLoading}
              empty={
                <EmptyState
                  icon="users"
                  title={t("id.noUsers")}
                  desc={t("id.demoUsersNote")}
                  action={
                    canWrite ? (
                      <button type="button" className="btn btn-primary btn-sm" onClick={openCreateUser}>
                        {t("id.newUser")}
                      </button>
                    ) : null
                  }
                />
              }
            />
          ) : (
            <DataTable
              columns={assignmentColumns}
              rows={filteredAssignments}
              rowKey={(row) => row.id}
              loading={rolesLoading}
              empty={
                <EmptyState
                  icon="key"
                  title={t("id.noAssignments")}
                  desc={t("id.assignmentDesc")}
                  action={
                    canWrite ? (
                      <button type="button" className="btn btn-primary btn-sm" onClick={openAssignment}>
                        {t("id.addAssignment")}
                      </button>
                    ) : null
                  }
                />
              }
            />
          )}
        </div>

        <div className="callout callout-info mt-16">
          <span className="callout-icon">
            <Icon name="info" size={16} />
          </span>
          <span>{t("id.assignmentDesc")}</span>
        </div>
      </div>

      <Modal
        open={!!userEditor}
        onClose={() => setUserEditor(null)}
        title={userEditor?.mode === "edit" ? t("id.editUser") : t("id.newUser")}
        footer={
          <>
            <button type="button" className="btn" onClick={() => setUserEditor(null)} disabled={savingUser}>
              {t("common.cancel")}
            </button>
            <button type="button" className="btn btn-primary" onClick={submitUser} disabled={savingUser}>
              {savingUser ? <span className="spinner" style={{ borderTopColor: "#fff" }} /> : null}
              {userEditor?.mode === "edit" ? t("common.save") : t("common.create")}
            </button>
          </>
        }
      >
        <Field label={t("id.displayName")} required error={userError}>
          <input
            className={`input ${userError ? "invalid" : ""}`}
            value={userForm.displayName}
            onChange={(event) => setUserForm({ ...userForm, displayName: event.target.value })}
            placeholder="Lucía Fernández"
            autoFocus
          />
        </Field>
        <Field label={t("id.userEmail")} required hint={t("id.emailHelp")}>
          <input
            className="input"
            type="email"
            value={userForm.email}
            onChange={(event) => setUserForm({ ...userForm, email: event.target.value })}
            placeholder="lucia@contoso.onmicrosoft.com"
          />
        </Field>
        <div className="field-row">
          <Field
            label={t("common.password")}
            required={userEditor?.mode === "create"}
            hint={userEditor?.mode === "edit" ? t("id.passwordKeep") : t("id.passwordHelp")}
          >
            <input
              className="input"
              type="password"
              value={userForm.password}
              onChange={(event) => setUserForm({ ...userForm, password: event.target.value })}
              placeholder="Azure123!"
              autoComplete="new-password"
            />
          </Field>
          <Field label={t("id.userRole")} hint={t("id.roleHelp")}>
            <select className="select" value={userForm.role} onChange={(event) => setUserForm({ ...userForm, role: event.target.value })}>
              {ROLE_DEFINITIONS.map((role) => (
                <option key={role.id} value={role.id}>
                  {roleLabel(role.id)}
                </option>
              ))}
            </select>
          </Field>
        </div>
        <div className="callout callout-info">
          <span className="callout-icon">
            <Icon name="info" size={15} />
          </span>
          <span>{t(ROLE_DESC_KEYS[userForm.role] || "id.roleDescReader")}</span>
        </div>
      </Modal>

      <Modal
        open={assignmentOpen}
        onClose={() => setAssignmentOpen(false)}
        title={t("id.newAssignment")}
        footer={
          <>
            <button type="button" className="btn" onClick={() => setAssignmentOpen(false)} disabled={savingAssignment}>
              {t("common.cancel")}
            </button>
            <button type="button" className="btn btn-primary" onClick={submitAssignment} disabled={savingAssignment}>
              {savingAssignment ? <span className="spinner" style={{ borderTopColor: "#fff" }} /> : null}
              {t("id.assignRole")}
            </button>
          </>
        }
      >
        <Field label={t("id.principal")} required error={assignmentError}>
          <select
            className={`select ${assignmentError ? "invalid" : ""}`}
            value={assignmentForm.principalId}
            onChange={(event) => setAssignmentForm({ ...assignmentForm, principalId: event.target.value })}
          >
            <option value="">{t("id.selectUser")}</option>
            {users.map((entry) => (
              <option key={entry.id} value={entry.id}>
                {entry.displayName} · {entry.email}
              </option>
            ))}
          </select>
        </Field>
        <Field label={t("common.role")} required>
          <select
            className="select"
            value={assignmentForm.role}
            onChange={(event) => setAssignmentForm({ ...assignmentForm, role: event.target.value })}
          >
            {ROLE_DEFINITIONS.map((role) => (
              <option key={role.id} value={role.id}>
                {roleLabel(role.id)}
              </option>
            ))}
          </select>
        </Field>
        <div className="field-row">
          <Field label={t("id.scopeType")}>
            <select
              className="select"
              value={assignmentForm.scopeType}
              onChange={(event) => {
                const scopeType = event.target.value;
                const nextScope =
                  scopeType === "subscription" ? subscriptions[0]?.id || "" : groups[0]?.id || "";
                setAssignmentForm({ ...assignmentForm, scopeType, scopeId: nextScope });
              }}
            >
              <option value="subscription">{t("id.subscriptionScope")}</option>
              <option value="rg">{t("id.rgScope")}</option>
            </select>
          </Field>
          <Field label={t("id.scope")} required hint={t("id.scopeHelp")}>
            <select
              className="select"
              value={assignmentForm.scopeId}
              onChange={(event) => setAssignmentForm({ ...assignmentForm, scopeId: event.target.value })}
            >
              <option value="">{assignmentForm.scopeType === "subscription" ? t("id.selectSubscription") : t("id.selectResourceGroup")}</option>
              {scopeOptions.map((option) => (
                <option key={option.id} value={option.id}>
                  {option.name}
                </option>
              ))}
            </select>
          </Field>
        </div>
        <div className="callout callout-info">
          <span className="callout-icon">
            <Icon name="info" size={15} />
          </span>
          <span>{t(ROLE_DESC_KEYS[assignmentForm.role] || "id.roleDescReader")}</span>
        </div>
      </Modal>

      <ConfirmDialog
        open={!!deletingUser}
        onClose={() => setDeletingUser(null)}
        onConfirm={confirmDeleteUser}
        title={t("id.deleteUserTitle")}
        message={deletingUser ? t("id.deleteUserDesc", { name: deletingUser.displayName }) : ""}
        confirmLabel={t("common.delete")}
        typeToConfirm={deletingUser?.email}
        loading={deleteUserLoading}
      />

      <ConfirmDialog
        open={!!removingAssignment}
        onClose={() => setRemovingAssignment(null)}
        onConfirm={confirmRemoveAssignment}
        title={t("id.removeAssignmentTitle")}
        message={
          removingAssignment
            ? t("id.removeAssignmentDesc", {
                name: removingAssignment.principalName,
                role: roleLabel(removingAssignment.role),
                scope: removingAssignment.scopeLabel,
              })
            : ""
        }
        confirmLabel={t("id.removeAssignment")}
        loading={removeLoading}
      />
    </>
  );
}
