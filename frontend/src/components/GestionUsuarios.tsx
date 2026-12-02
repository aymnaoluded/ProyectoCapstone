import React, { useEffect, useState, useCallback } from "react";
import {
  Users,
  UserCheck,
  Search,
  Plus,
  UserPlus,
  Headphones,
  Home,
  AlertCircle,
  MailCheck,
  Ban,
  RotateCcw,
  History,
  Building2,
  Send,
  AlertTriangle,
  CheckCircle2,
  CheckCircle,
  ShieldAlert,
} from "lucide-react";

import { API_URL } from "../utils/api";
import { useToast } from "../context/ToastContext";
import type { UsuarioAdmin, EventoHistorialSuspension } from "../types";
import { EncabezadoPagina, BotonRecargar, Kpi, EstadoVacio, Aviso } from "./ui/Pagina";
import { Modal } from "./ui/Modal";
import { IndicadorVentanas } from "./ui/Fachada";
import { Esqueleto } from "./ui/Skeleton";

const ROLES = [
  { id: 1, nombre: "Administrador" },
  { id: 2, nombre: "Ejecutivo" },
  { id: 3, nombre: "Cliente" },
];

const CLASE_ROL: Record<string, string> = {
  Administrador: "bg-noche text-menta",
  Ejecutivo: "insignia-coral",
  Cliente: "insignia-proceso",
};

function getToken(): string | null {
  return localStorage.getItem("access_token");
}

function obtenerMensajeError(data: unknown): string {
  if (!data || typeof data !== "object") {
    return "No se pudo completar la operación.";
  }

  const detalle = (data as { detail?: unknown }).detail;

  if (typeof detalle === "string") {
    return detalle;
  }

  if (Array.isArray(detalle)) {
    return detalle
      .map((error: unknown) => {
        if (!error || typeof error !== "object") {
          return "Error de validación.";
        }
        const item = error as { loc?: Array<string | number>; msg?: string };
        const campo = Array.isArray(item.loc) ? item.loc.join(".") : "Campo desconocido";
        return `${campo}: ${item.msg || "Valor inválido"}`;
      })
      .join(" | ");
  }

  return "No se pudo completar la operación.";
}

// ============================================================
// MODAL PARA CREAR UN USUARIO NUEVO
// ============================================================

interface ModalAgregarUsuarioProps {
  abierto: boolean;
  onClose: () => void;
  onUsuarioCreado: (correoEnviado: boolean) => void;
}

const ModalAgregarUsuario: React.FC<ModalAgregarUsuarioProps> = ({ abierto, onClose, onUsuarioCreado }) => {
  const [nombre, setNombre] = useState("");
  const [apellido, setApellido] = useState("");
  const [correo, setCorreo] = useState("");
  const [rol, setRol] = useState(3);
  const [comunidad, setComunidad] = useState("Edificio Central");
  const [departamento, setDepartamento] = useState("");

  const [enviando, setEnviando] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const [abiertoPrevio, setAbiertoPrevio] = useState(abierto);
  if (abiertoPrevio !== abierto) {
    setAbiertoPrevio(abierto);
    if (abierto) {
      setNombre("");
      setApellido("");
      setCorreo("");
      setRol(3);
      setComunidad("Edificio Central");
      setDepartamento("");
      setError(null);
    }
  }

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);

    const token = getToken();
    if (!token) {
      setError("Tu sesión ha expirado. Vuelve a iniciar sesión.");
      return;
    }

    if (!nombre.trim() || !apellido.trim() || !correo.trim()) {
      setError("Debes completar todos los campos obligatorios.");
      return;
    }

    setEnviando(true);

    try {
      const res = await fetch(`${API_URL}/api/admin/usuarios`, {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          Authorization: `Bearer ${token}`,
        },
        body: JSON.stringify({
          nombre: nombre.trim(),
          apellido: apellido.trim(),
          correo: correo.trim().toLowerCase(),
          rol,
          comunidad: comunidad.trim() || "Edificio Central",
          departamento: departamento.trim() || null,
        }),
      });

      const data = await res.json().catch(() => null);

      if (!res.ok) {
        throw new Error(obtenerMensajeError(data));
      }

      onUsuarioCreado(data?.correo_enviado === true);
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : "Ocurrió un error inesperado.");
    } finally {
      setEnviando(false);
    }
  };

  return (
    <Modal
      abierto={abierto}
      onCerrar={onClose}
      bloqueado={enviando}
      ancho="md"
      icono={<UserPlus size={18} />}
      titulo="Agregar usuario o residente"
      descripcion="La persona recibirá un correo con un enlace seguro para activar su cuenta y crear su contraseña."
      pie={
        <>
          <button type="button" onClick={onClose} disabled={enviando} className="boton boton-fantasma">
            Cancelar
          </button>
          <button type="submit" form="form-nuevo-usuario" disabled={enviando} className="boton boton-primario">
            {enviando ? <IndicadorVentanas /> : <UserPlus size={16} />}
            {enviando ? "Creando…" : "Crear usuario"}
          </button>
        </>
      }
    >
      <form id="form-nuevo-usuario" onSubmit={handleSubmit} className="space-y-4 pb-2">
        <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
          <div>
            <label htmlFor="nuevo-usuario-nombre" className="etiqueta">
              Nombre *
            </label>
            <input
              id="nuevo-usuario-nombre"
              type="text"
              required
              maxLength={100}
              value={nombre}
              onChange={(e) => setNombre(e.target.value)}
              autoComplete="given-name"
              placeholder="Ej. Juan"
              className="campo"
            />
          </div>
          <div>
            <label htmlFor="nuevo-usuario-apellido" className="etiqueta">
              Apellido *
            </label>
            <input
              id="nuevo-usuario-apellido"
              type="text"
              required
              maxLength={100}
              value={apellido}
              onChange={(e) => setApellido(e.target.value)}
              autoComplete="family-name"
              placeholder="Ej. Pérez"
              className="campo"
            />
          </div>
        </div>

        <div>
          <label htmlFor="nuevo-usuario-correo" className="etiqueta">
            Correo electrónico *
          </label>
          <input
            id="nuevo-usuario-correo"
            type="email"
            required
            value={correo}
            onChange={(e) => setCorreo(e.target.value)}
            autoComplete="email"
            placeholder="residente@comunidad.cl"
            className="campo"
          />
        </div>

        <fieldset>
          <legend className="etiqueta">Rol en la plataforma</legend>
          <div className="grid grid-cols-3 gap-2" role="radiogroup">
            {ROLES.map((r) => (
              <label
                key={r.id}
                className={`flex flex-col items-center gap-1.5 rounded-xl border px-2 py-3 text-[0.8125rem] font-semibold cursor-pointer transition-all
                  has-[:focus-visible]:ring-2 has-[:focus-visible]:ring-petroleo
                  ${rol === r.id ? "border-petroleo bg-menta-2 text-petroleo-hover" : "border-linea-fuerte text-tinta-2 hover:border-tinta-3"}`}
              >
                <input
                  type="radio"
                  name="nuevo-usuario-rol"
                  value={r.id}
                  checked={rol === r.id}
                  onChange={() => setRol(r.id)}
                  className="sr-only"
                />
                {r.id === 1 ? <Users size={17} /> : r.id === 2 ? <Headphones size={17} /> : <Home size={17} />}
                {r.nombre}
              </label>
            ))}
          </div>
        </fieldset>

        {rol === 3 && (
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-3 pt-1 border-t border-linea">
            <div>
              <label htmlFor="nuevo-usuario-comunidad" className="etiqueta">
                Edificio o condominio
              </label>
              <input
                id="nuevo-usuario-comunidad"
                type="text"
                value={comunidad}
                onChange={(e) => setComunidad(e.target.value)}
                placeholder="Ej. Condominio Las Palmas"
                className="campo"
              />
            </div>
            <div>
              <label htmlFor="nuevo-usuario-depto" className="etiqueta">
                Departamento / Unidad
              </label>
              <input
                id="nuevo-usuario-depto"
                type="text"
                value={departamento}
                onChange={(e) => setDepartamento(e.target.value)}
                placeholder="Ej. Torre A - Depto 402"
                className="campo"
              />
            </div>
          </div>
        )}

        {error && <Aviso icono={<AlertCircle size={16} />}>{error}</Aviso>}
      </form>
    </Modal>
  );
};

// ============================================================
// MODAL PARA SUSPENDER CUENTA
// ============================================================

interface ModalSuspenderProps {
  usuario: UsuarioAdmin | null;
  abierto: boolean;
  onClose: () => void;
  onExito: () => void;
}

const ModalSuspender: React.FC<ModalSuspenderProps> = ({ usuario, abierto, onClose, onExito }) => {
  const toast = useToast();
  const [motivo, setMotivo] = useState("Pagos pendientes de gastos comunes");
  const [enviarEmail, setEnviarEmail] = useState(true);
  const [enviando, setEnviando] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (abierto) {
      setMotivo("Pagos pendientes de gastos comunes");
      setEnviarEmail(true);
      setError(null);
    }
  }, [abierto]);

  if (!usuario) return null;

  const handleSuspender = async (e: React.FormEvent) => {
    e.preventDefault();
    const token = getToken();
    if (!token) return;

    setEnviando(true);
    setError(null);

    try {
      const res = await fetch(`${API_URL}/api/admin/usuarios/${usuario.id_usuario}/suspender`, {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          Authorization: `Bearer ${token}`,
        },
        body: JSON.stringify({
          motivo: motivo.trim() || "Pagos pendientes de gastos comunes",
          enviar_email: enviarEmail,
        }),
      });

      const data = await res.json().catch(() => null);
      if (!res.ok) {
        throw new Error(obtenerMensajeError(data));
      }

      toast.exito(
        "Cuenta suspendida temporalmente",
        `Se ha desactivado el acceso a ${usuario.nombre}. ${
          data.email_enviado ? "Notificación despachada por correo." : "No se pudo despachar el correo."
        }`
      );
      onExito();
      onClose();
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : "Error al suspender la cuenta.");
    } finally {
      setEnviando(false);
    }
  };

  return (
    <Modal
      abierto={abierto}
      onCerrar={onClose}
      bloqueado={enviando}
      ancho="md"
      icono={<Ban size={18} className="text-coral" />}
      titulo="Suspender cuenta temporalmente"
      descripcion="Restringe el acceso al chatbot y funcionalidades privadas por morosidad en gastos comunes."
      pie={
        <>
          <button type="button" onClick={onClose} disabled={enviando} className="boton boton-fantasma">
            Cancelar
          </button>
          <button
            type="submit"
            form="form-suspender-usuario"
            disabled={enviando}
            className="boton bg-coral hover:bg-coral-tinta text-blanco"
          >
            {enviando ? <IndicadorVentanas /> : <Ban size={16} />}
            {enviando ? "Suspendiendo…" : "Confirmar suspensión temporal"}
          </button>
        </>
      }
    >
      <form id="form-suspender-usuario" onSubmit={handleSuspender} className="space-y-4 pb-2">
        {/* Resumen del residente */}
        <div className="p-3.5 bg-papel-2 rounded-xl border border-linea space-y-1">
          <p className="text-[0.875rem] font-semibold text-tinta">{usuario.nombre}</p>
          <p className="text-[0.8125rem] text-tinta-2">{usuario.correo}</p>
          <p className="text-[0.75rem] text-tinta-3 flex items-center gap-1.5 mt-1">
            <Building2 size={13} /> {usuario.comunidad}
            {usuario.departamento ? ` — ${usuario.departamento}` : ""}
          </p>
        </div>

        <div>
          <label htmlFor="motivo-suspension" className="etiqueta">
            Motivo de la suspensión *
          </label>
          <textarea
            id="motivo-suspension"
            required
            rows={3}
            value={motivo}
            onChange={(e) => setMotivo(e.target.value)}
            placeholder="Detalle el periodo o motivo de los gastos comunes pendientes…"
            className="campo"
          />
          <p className="text-[0.75rem] text-tinta-3 mt-1">
            Este motivo se registrará en el historial de la comunidad y se incluirá en el correo oficial.
          </p>
        </div>

        <label className="flex items-start gap-2.5 cursor-pointer text-[0.8125rem] text-tinta-2 select-none">
          <input
            type="checkbox"
            checked={enviarEmail}
            onChange={(e) => setEnviarEmail(e.target.checked)}
            className="mt-0.5 rounded border-linea-fuerte text-petroleo focus:ring-petroleo"
          />
          <span>
            Enviar automáticamente la notificación oficial por correo electrónico a{" "}
            <strong className="text-tinta">{usuario.correo}</strong>.
          </span>
        </label>

        <div className="p-3 bg-coral-suave/30 border border-coral-suave rounded-xl text-[0.8125rem] text-tinta space-y-1">
          <p className="font-semibold flex items-center gap-1.5 text-coral-tinta">
            <ShieldAlert size={15} /> Protección y preservación de datos
          </p>
          <p className="text-tinta-2">
            La suspensión es temporal y reversible. No se eliminará ningún ticket, conversación, archivo o dato histórico del
            residente.
          </p>
        </div>

        {error && <Aviso icono={<AlertCircle size={16} />}>{error}</Aviso>}
      </form>
    </Modal>
  );
};

// ============================================================
// MODAL PARA REACTIVAR CUENTA
// ============================================================

interface ModalReactivarProps {
  usuario: UsuarioAdmin | null;
  abierto: boolean;
  onClose: () => void;
  onExito: () => void;
}

const ModalReactivar: React.FC<ModalReactivarProps> = ({ usuario, abierto, onClose, onExito }) => {
  const toast = useToast();
  const [motivo, setMotivo] = useState("Regularización de pago de gastos comunes");
  const [marcarAlDia, setMarcarAlDia] = useState(true);
  const [enviarEmail, setEnviarEmail] = useState(true);
  const [enviando, setEnviando] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (abierto) {
      setMotivo("Regularización de pago de gastos comunes");
      setMarcarAlDia(true);
      setEnviarEmail(true);
      setError(null);
    }
  }, [abierto]);

  if (!usuario) return null;

  const handleReactivar = async (e: React.FormEvent) => {
    e.preventDefault();
    const token = getToken();
    if (!token) return;

    setEnviando(true);
    setError(null);

    try {
      const res = await fetch(`${API_URL}/api/admin/usuarios/${usuario.id_usuario}/reactivar`, {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          Authorization: `Bearer ${token}`,
        },
        body: JSON.stringify({
          motivo: motivo.trim() || "Regularización de pago de gastos comunes",
          marcar_al_dia: marcarAlDia,
          enviar_email: enviarEmail,
        }),
      });

      const data = await res.json().catch(() => null);
      if (!res.ok) {
        throw new Error(obtenerMensajeError(data));
      }

      toast.exito(
        "Cuenta reactivada exitosamente",
        `Se ha restablecido el acceso a ${usuario.nombre}. ${
          data.email_enviado ? "Correo de confirmación despachado." : ""
        }`
      );
      onExito();
      onClose();
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : "Error al reactivar la cuenta.");
    } finally {
      setEnviando(false);
    }
  };

  return (
    <Modal
      abierto={abierto}
      onCerrar={onClose}
      bloqueado={enviando}
      ancho="md"
      icono={<CheckCircle size={18} className="text-exito" />}
      titulo="Reactivar cuenta de residente"
      descripcion="Restablece el acceso a la plataforma una vez regularizada la situación de pago."
      pie={
        <>
          <button type="button" onClick={onClose} disabled={enviando} className="boton boton-fantasma">
            Cancelar
          </button>
          <button type="submit" form="form-reactivar-usuario" disabled={enviando} className="boton boton-primario">
            {enviando ? <IndicadorVentanas /> : <RotateCcw size={16} />}
            {enviando ? "Reactivando…" : "Confirmar reactivación"}
          </button>
        </>
      }
    >
      <form id="form-reactivar-usuario" onSubmit={handleReactivar} className="space-y-4 pb-2">
        <div className="p-3.5 bg-papel-2 rounded-xl border border-linea space-y-1">
          <p className="text-[0.875rem] font-semibold text-tinta">{usuario.nombre}</p>
          <p className="text-[0.8125rem] text-tinta-2">{usuario.correo}</p>
          <p className="text-[0.75rem] text-coral font-medium mt-1">
            Motivo suspensión: {usuario.motivo_suspension || "Gastos comunes pendientes"}
          </p>
        </div>

        <div>
          <label htmlFor="motivo-reactivacion" className="etiqueta">
            Nota o motivo de reactivación
          </label>
          <input
            id="motivo-reactivacion"
            type="text"
            value={motivo}
            onChange={(e) => setMotivo(e.target.value)}
            placeholder="Ej. Comprobante de pago verificado por administración"
            className="campo"
          />
        </div>

        <div className="space-y-2.5">
          <label className="flex items-center gap-2.5 cursor-pointer text-[0.8125rem] text-tinta-2 select-none">
            <input
              type="checkbox"
              checked={marcarAlDia}
              onChange={(e) => setMarcarAlDia(e.target.checked)}
              className="rounded border-linea-fuerte text-petroleo focus:ring-petroleo"
            />
            <span>
              Marcar estado de gastos comunes como <strong className="text-exito">"Al día"</strong>.
            </span>
          </label>

          <label className="flex items-center gap-2.5 cursor-pointer text-[0.8125rem] text-tinta-2 select-none">
            <input
              type="checkbox"
              checked={enviarEmail}
              onChange={(e) => setEnviarEmail(e.target.checked)}
              className="rounded border-linea-fuerte text-petroleo focus:ring-petroleo"
            />
            <span>Enviar correo automático informando que la cuenta ha sido habilitada nuevamente.</span>
          </label>
        </div>

        {error && <Aviso icono={<AlertCircle size={16} />}>{error}</Aviso>}
      </form>
    </Modal>
  );
};

// ============================================================
// MODAL HISTORIAL DE SUSPENSIONES
// ============================================================

interface ModalHistorialProps {
  usuario: UsuarioAdmin | null;
  abierto: boolean;
  onClose: () => void;
  onActualizarLista: () => void;
}

const ModalHistorial: React.FC<ModalHistorialProps> = ({ usuario, abierto, onClose, onActualizarLista }) => {
  const toast = useToast();
  const [historial, setHistorial] = useState<EventoHistorialSuspension[]>([]);
  const [cargando, setCargando] = useState(true);
  const [reintentando, setReintentando] = useState(false);

  const cargarHistorial = useCallback(async () => {
    if (!usuario) return;
    const token = getToken();
    if (!token) return;

    setCargando(true);
    try {
      const res = await fetch(`${API_URL}/api/admin/usuarios/${usuario.id_usuario}/historial-suspensiones`, {
        headers: { Authorization: `Bearer ${token}` },
      });
      if (res.ok) {
        const data = await res.json();
        setHistorial(data.historial || []);
      }
    } catch (err) {
      console.error("Error al cargar historial:", err);
    } finally {
      setCargando(false);
    }
  }, [usuario]);

  useEffect(() => {
    if (abierto && usuario) {
      cargarHistorial();
    }
  }, [abierto, usuario, cargarHistorial]);

  if (!usuario) return null;

  const handleReintentarEmail = async () => {
    const token = getToken();
    if (!token) return;

    setReintentando(true);
    try {
      const res = await fetch(
        `${API_URL}/api/admin/usuarios/${usuario.id_usuario}/reintentar-notificacion-suspension`,
        {
          method: "POST",
          headers: { Authorization: `Bearer ${token}` },
        }
      );
      const data = await res.json().catch(() => null);
      if (res.ok) {
        toast.exito("Notificación enviada", "Se ha reintentado el despacho del correo de suspensión.");
        cargarHistorial();
        onActualizarLista();
      } else {
        toast.aviso("Atención", data?.detail || "No se pudo reenviar la notificación.");
      }
    } catch (err) {
      console.error("Error al reintentar correo:", err);
      toast.error("Error", "Ocurrió un fallo al comunicar con el servidor.");
    } finally {
      setReintentando(false);
    }
  };

  return (
    <Modal
      abierto={abierto}
      onCerrar={onClose}
      ancho="lg"
      icono={<History size={18} />}
      titulo="Historial de suspensiones y reactivaciones"
      descripcion={`Registro cronológico de cambios de estado y notificaciones para ${usuario.nombre}.`}
      pie={
        <div className="flex items-center justify-between w-full">
          {usuario.suspendido && (
            <button
              type="button"
              onClick={handleReintentarEmail}
              disabled={reintentando}
              className="boton boton-secundario text-[0.8125rem]"
            >
              {reintentando ? <IndicadorVentanas /> : <Send size={14} />}
              Reintentar envío de correo
            </button>
          )}
          <button type="button" onClick={onClose} className="boton boton-fantasma ml-auto">
            Cerrar
          </button>
        </div>
      }
    >
      <div className="space-y-4 pb-2">
        {/* Cabecera resumen */}
        <div className="grid grid-cols-1 sm:grid-cols-3 gap-2.5 p-3.5 bg-papel-2 rounded-xl border border-linea text-[0.8125rem]">
          <div>
            <span className="text-tinta-3 block text-[0.75rem]">Residente</span>
            <span className="font-semibold text-tinta">{usuario.nombre}</span>
          </div>
          <div>
            <span className="text-tinta-3 block text-[0.75rem]">Edificio / Unidad</span>
            <span className="font-medium text-tinta">
              {usuario.comunidad} {usuario.departamento ? `— ${usuario.departamento}` : ""}
            </span>
          </div>
          <div>
            <span className="text-tinta-3 block text-[0.75rem]">Estado actual</span>
            <span
              className={`inline-flex items-center gap-1.5 px-2 py-0.5 rounded-full text-[0.75rem] font-semibold mt-0.5 ${
                usuario.suspendido ? "bg-coral-suave text-coral-tinta" : "bg-exito-suave text-exito"
              }`}
            >
              {usuario.suspendido ? <Ban size={12} /> : <CheckCircle size={12} />}
              {usuario.suspendido ? "Suspendida" : "Activa"}
            </span>
          </div>
        </div>

        {/* Lista de eventos */}
        <div className="superficie overflow-hidden border border-linea">
          {cargando ? (
            <div className="p-6 space-y-3">
              {[0, 1].map((i) => (
                <div key={i} className="flex items-center gap-3">
                  <Esqueleto className="w-8 h-8 rounded-full" />
                  <div className="flex-1 space-y-1.5">
                    <Esqueleto className="h-3 w-1/4" />
                    <Esqueleto className="h-2.5 w-1/2" />
                  </div>
                </div>
              ))}
            </div>
          ) : historial.length === 0 ? (
            <div className="p-8 text-center text-tinta-3 text-[0.875rem]">
              No existen registros de suspensión o reactivación para esta cuenta.
            </div>
          ) : (
            <div className="overflow-x-auto">
              <table className="tabla !text-[0.8125rem]">
                <thead>
                  <tr>
                    <th>Fecha y hora</th>
                    <th>Acción</th>
                    <th>Administrador</th>
                    <th>Motivo</th>
                    <th>Notificación</th>
                  </tr>
                </thead>
                <tbody>
                  {historial.map((ev) => (
                    <tr key={ev.id_suspension}>
                      <td className="text-tinta-2 tabular-nums whitespace-nowrap">{ev.fecha}</td>
                      <td>
                        <span
                          className={`insignia insignia-sin-punto ${
                            ev.accion === "SUSPENSION"
                              ? "insignia-coral"
                              : ev.accion === "REACTIVACION"
                              ? "insignia-resuelto"
                              : "insignia-proceso"
                          }`}
                        >
                          {ev.accion === "SUSPENSION"
                            ? "Suspensión"
                            : ev.accion === "REACTIVACION"
                            ? "Reactivación"
                            : "Reintento correo"}
                        </span>
                      </td>
                      <td className="text-tinta font-medium">{ev.admin_nombre}</td>
                      <td className="text-tinta-2 max-w-xs truncate" title={ev.motivo}>
                        {ev.motivo || "—"}
                      </td>
                      <td>
                        <span
                          className={`inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[0.6875rem] font-semibold ${
                            ev.email_estado === "ENVIADO"
                              ? "bg-exito-suave text-exito"
                              : ev.email_estado === "SIMULADO"
                              ? "bg-papel-2 text-tinta-2 border border-linea"
                              : "bg-coral-suave text-coral-tinta"
                          }`}
                        >
                          {ev.email_estado === "ENVIADO" ? (
                            <>
                              <CheckCircle2 size={11} /> Enviado
                            </>
                          ) : ev.email_estado === "SIMULADO" ? (
                            <>
                              <MailCheck size={11} /> Simulado (dev)
                            </>
                          ) : (
                            <>
                              <AlertCircle size={11} /> {ev.email_error ? "Error al enviar" : "Pendiente"}
                            </>
                          )}
                        </span>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>
      </div>
    </Modal>
  );
};

// ============================================================
// COMPONENTE PRINCIPAL: GESTIÓN DE USUARIOS
// ============================================================

export const GestionUsuarios: React.FC = () => {
  const toast = useToast();
  const [usuarios, setUsuarios] = useState<UsuarioAdmin[]>([]);
  const [cargando, setCargando] = useState(true);
  const [busqueda, setBusqueda] = useState("");
  const [filtroTab, setFiltroTab] = useState<"todos" | "residentes" | "suspendidos" | "pendientes_pago">("todos");

  // Estados de modales
  const [modalCrearAbierto, setModalCrearAbierto] = useState(false);
  const [usuarioSuspender, setUsuarioSuspender] = useState<UsuarioAdmin | null>(null);
  const [usuarioReactivar, setUsuarioReactivar] = useState<UsuarioAdmin | null>(null);
  const [usuarioHistorial, setUsuarioHistorial] = useState<UsuarioAdmin | null>(null);

  const cargarUsuarios = async () => {
    setCargando(true);
    try {
      const token = getToken();
      const res = await fetch(`${API_URL}/api/admin/usuarios?t=${Date.now()}`, {
        cache: "no-store",
        headers: {
          ...(token ? { Authorization: `Bearer ${token}` } : {}),
        },
      });

      if (res.ok) {
        setUsuarios(await res.json());
      } else {
        console.error("No se pudo cargar la lista de usuarios:", res.status);
      }
    } catch (err) {
      console.error("Error al cargar lista de usuarios:", err);
    } finally {
      setCargando(false);
    }
  };

  useEffect(() => {
    cargarUsuarios();
    const interval = setInterval(cargarUsuarios, 15000);
    return () => clearInterval(interval);
  }, []);

  const handleUsuarioCreado = (correoEnviado: boolean) => {
    setModalCrearAbierto(false);
    void cargarUsuarios();

    if (correoEnviado) {
      toast.exito("Usuario creado correctamente", "Se envió el correo de activación al nuevo usuario.");
    } else {
      toast.aviso(
        "Usuario creado con advertencia",
        "La cuenta fue creada, pero no se pudo confirmar el envío del correo de activación."
      );
    }
  };

  // Filtrado de usuarios
  const filtrados = usuarios.filter((u) => {
    const coincideTexto =
      u.nombre.toLowerCase().includes(busqueda.toLowerCase()) ||
      u.correo.toLowerCase().includes(busqueda.toLowerCase()) ||
      u.rol_nombre.toLowerCase().includes(busqueda.toLowerCase()) ||
      (u.comunidad && u.comunidad.toLowerCase().includes(busqueda.toLowerCase())) ||
      (u.departamento && u.departamento.toLowerCase().includes(busqueda.toLowerCase()));

    if (!coincideTexto) return false;

    if (filtroTab === "residentes") return u.rol_nombre === "Cliente";
    if (filtroTab === "suspendidos") return u.suspendido;
    if (filtroTab === "pendientes_pago") return u.estado_gastos_comunes === "Pendiente" && u.rol_nombre === "Cliente";

    return true;
  });

  const totalOnline = usuarios.filter((u) => u.online).length;
  const totalSuspendidos = usuarios.filter((u) => u.suspendido).length;
  const totalGastosPendientes = usuarios.filter((u) => u.estado_gastos_comunes === "Pendiente" && u.rol_nombre === "Cliente").length;
  const totalResidentes = usuarios.filter((u) => u.rol_nombre === "Cliente").length;
  const cargaInicial = cargando && usuarios.length === 0;

  const conexion = (u: UsuarioAdmin) =>
    u.online ? (
      <span className="inline-flex items-center gap-1.5 text-[0.8125rem] font-semibold text-tinta">
        <span className="ventana ventana-encendida w-[7px] h-[9px]" aria-hidden="true" /> En línea
      </span>
    ) : (
      <span className="inline-flex items-center gap-1.5 text-[0.8125rem] text-tinta-2">
        <span className="ventana ventana-clara w-[7px] h-[9px]" aria-hidden="true" /> Desconectado
      </span>
    );

  return (
    <div className="flex-1 min-h-0 overflow-y-auto barra-fina">
      <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 pt-6 sm:pt-8 pb-12 space-y-7">
        <EncabezadoPagina
          ceja="Administración"
          titulo={
            <>
              Gestión de <em>usuarios y residentes</em>
            </>
          }
          descripcion="Supervisión de cuentas, suspensión temporal por falta de pago de gastos comunes y reactivaciones con notificación automática."
          acciones={
            <>
              <BotonRecargar onClick={cargarUsuarios} cargando={cargando} soloIcono etiqueta="Actualizar usuarios" />
              <button type="button" onClick={() => setModalCrearAbierto(true)} className="boton boton-primario">
                <Plus size={17} />
                Agregar usuario
              </button>
            </>
          }
        />

        {/* KPIs clave */}
        <div className="grid grid-cols-2 lg:grid-cols-4 gap-3 sm:gap-4 escalonado">
          <Kpi etiqueta="Cuentas registradas" valor={usuarios.length} detalle="En la plataforma" icono={<Users size={16} />} />
          <Kpi etiqueta="En línea" valor={totalOnline} detalle="Conectadas en tiempo real" icono={<UserCheck size={16} />} tono="luz" />
          <Kpi
            etiqueta="Suspendidas"
            valor={totalSuspendidos}
            detalle="Por gastos comunes"
            icono={<Ban size={16} />}
            tono={totalSuspendidos > 0 ? "coral" : undefined}
          />
          <Kpi
            etiqueta="Gastos pendientes"
            valor={totalGastosPendientes}
            detalle={`${totalResidentes} residentes en total`}
            icono={<AlertTriangle size={16} />}
            tono={totalGastosPendientes > 0 ? "coral" : "exito"}
          />
        </div>

        {/* Barra de pestañas y búsqueda */}
        <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 pt-1">
          {/* Tabs rápidas */}
          <div className="flex items-center gap-1 bg-papel-2 p-1 rounded-xl border border-linea text-[0.8125rem] self-start overflow-x-auto max-w-full">
            <button
              type="button"
              onClick={() => setFiltroTab("todos")}
              className={`px-3 py-1.5 rounded-lg font-semibold transition-all ${
                filtroTab === "todos"
                  ? "bg-superficie text-tinta shadow-sm"
                  : "text-tinta-2 hover:text-tinta"
              }`}
            >
              Todos ({usuarios.length})
            </button>
            <button
              type="button"
              onClick={() => setFiltroTab("residentes")}
              className={`px-3 py-1.5 rounded-lg font-semibold transition-all ${
                filtroTab === "residentes"
                  ? "bg-superficie text-tinta shadow-sm"
                  : "text-tinta-2 hover:text-tinta"
              }`}
            >
              Residentes ({totalResidentes})
            </button>
            <button
              type="button"
              onClick={() => setFiltroTab("suspendidos")}
              className={`px-3 py-1.5 rounded-lg font-semibold transition-all flex items-center gap-1.5 ${
                filtroTab === "suspendidos"
                  ? "bg-superficie text-coral shadow-sm"
                  : "text-tinta-2 hover:text-coral"
              }`}
            >
              <Ban size={13} />
              Suspendidos ({totalSuspendidos})
            </button>
            <button
              type="button"
              onClick={() => setFiltroTab("pendientes_pago")}
              className={`px-3 py-1.5 rounded-lg font-semibold transition-all flex items-center gap-1.5 ${
                filtroTab === "pendientes_pago"
                  ? "bg-superficie text-amber-700 shadow-sm"
                  : "text-tinta-2 hover:text-tinta"
              }`}
            >
              <AlertTriangle size={13} />
              Con pagos pendientes ({totalGastosPendientes})
            </button>
          </div>

          {/* Campo de búsqueda */}
          <div className="relative w-full sm:max-w-xs">
            <Search size={16} className="absolute left-3.5 top-1/2 -translate-y-1/2 text-tinta-3 pointer-events-none" />
            <input
              type="search"
              value={busqueda}
              onChange={(e) => setBusqueda(e.target.value)}
              placeholder="Buscar por nombre, correo, edificio…"
              aria-label="Buscar usuarios"
              className="campo !pl-10 !rounded-full !min-h-[2.35rem] !text-[0.8125rem]"
            />
          </div>
        </div>

        {/* Tabla principal */}
        <div className="superficie overflow-hidden border border-linea">
          {cargaInicial ? (
            <div className="p-6 space-y-4" role="status" aria-label="Cargando usuarios">
              {[0, 1, 2, 3].map((i) => (
                <div key={i} className="flex items-center gap-4">
                  <Esqueleto className="w-9 h-10 !rounded-t-full" />
                  <div className="flex-1 space-y-2">
                    <Esqueleto className="h-3.5 w-1/3" />
                    <Esqueleto className="h-3 w-1/2" />
                  </div>
                </div>
              ))}
            </div>
          ) : filtrados.length === 0 ? (
            <EstadoVacio
              compacto
              titulo={usuarios.length === 0 ? "Aún no hay usuarios" : "Sin coincidencias"}
              descripcion={
                usuarios.length === 0
                  ? "Agrega la primera cuenta para comenzar."
                  : `Ningún usuario coincide con los filtros aplicados.`
              }
            />
          ) : (
            <>
              {/* Escritorio: tabla enriquecida */}
              <div className="hidden lg:block overflow-x-auto">
                <table className="tabla">
                  <caption className="sr-only">Usuarios y residentes de la plataforma</caption>
                  <thead>
                    <tr>
                      <th scope="col">Residente / Usuario</th>
                      <th scope="col">Edificio / Condominio</th>
                      <th scope="col">Rol</th>
                      <th scope="col">Gastos Comunes</th>
                      <th scope="col">Estado Cuenta</th>
                      <th scope="col">Notificación</th>
                      <th scope="col" className="text-right">Acciones</th>
                    </tr>
                  </thead>
                  <tbody>
                    {filtrados.map((u) => {
                      const esCliente = u.rol_nombre === "Cliente";
                      const estaSuspendido = u.suspendido;

                      return (
                        <tr
                          key={u.id_usuario}
                          className={estaSuspendido ? "bg-coral-suave/20 hover:bg-coral-suave/30 transition-colors" : ""}
                        >
                          <td>
                            <div className="flex items-center gap-3">
                              <span
                                className={`arco grid place-items-center w-8 h-9 shrink-0 text-[0.8125rem] font-semibold ${
                                  estaSuspendido
                                    ? "bg-coral-suave text-coral-tinta"
                                    : "bg-papel-2 text-tinta-2"
                                }`}
                              >
                                {u.nombre.trim().charAt(0).toUpperCase()}
                              </span>
                              <div className="min-w-0">
                                <div className="flex items-center gap-2">
                                  <p className="font-semibold text-tinta truncate">{u.nombre}</p>
                                  {conexion(u)}
                                </div>
                                <p className="text-[0.75rem] text-tinta-2 truncate">{u.correo}</p>
                              </div>
                            </div>
                          </td>

                          <td>
                            <div className="text-[0.8125rem]">
                              <p className="font-medium text-tinta flex items-center gap-1">
                                <Building2 size={13} className="text-tinta-3" />
                                {u.comunidad || "Edificio Central"}
                              </p>
                              {u.departamento && (
                                <p className="text-[0.75rem] text-tinta-3">{u.departamento}</p>
                              )}
                            </div>
                          </td>

                          <td>
                            <span className={`insignia insignia-sin-punto ${CLASE_ROL[u.rol_nombre] ?? "insignia-cerrado"}`}>
                              {u.rol_nombre}
                            </span>
                          </td>

                          <td>
                            {esCliente ? (
                              <span
                                className={`insignia ${
                                  u.estado_gastos_comunes === "Pendiente"
                                    ? "insignia-pendiente"
                                    : "insignia-resuelto"
                                }`}
                              >
                                {u.estado_gastos_comunes === "Pendiente" ? "Pendiente" : "Al día"}
                              </span>
                            ) : (
                              <span className="text-tinta-3 text-[0.75rem]">No aplica</span>
                            )}
                          </td>

                          <td>
                            {estaSuspendido ? (
                              <div>
                                <span className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full text-[0.75rem] font-semibold bg-coral-suave text-coral-tinta border border-coral/20">
                                  <Ban size={12} /> Suspendida
                                </span>
                                {u.motivo_suspension && (
                                  <p className="text-[0.6875rem] text-coral-tinta/80 mt-1 max-w-[200px] truncate" title={u.motivo_suspension}>
                                    {u.motivo_suspension}
                                  </p>
                                )}
                              </div>
                            ) : (
                              <span className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full text-[0.75rem] font-semibold bg-exito-suave text-exito border border-exito/20">
                                <CheckCircle size={12} /> Activa
                              </span>
                            )}
                          </td>

                          <td>
                            {estaSuspendido ? (
                              <span
                                className={`inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[0.6875rem] font-semibold ${
                                  u.ultimo_email_estado === "ENVIADO"
                                    ? "bg-exito-suave text-exito"
                                    : u.ultimo_email_estado === "SIMULADO"
                                    ? "bg-papel-2 text-tinta-2 border border-linea"
                                    : "bg-coral-suave text-coral-tinta"
                                }`}
                              >
                                {u.ultimo_email_estado === "ENVIADO" ? (
                                  <>
                                    <CheckCircle2 size={11} /> Enviado
                                  </>
                                ) : u.ultimo_email_estado === "SIMULADO" ? (
                                  <>
                                    <MailCheck size={11} /> Simulado
                                  </>
                                ) : (
                                  <>
                                    <AlertCircle size={11} /> Error
                                  </>
                                )}
                              </span>
                            ) : (
                              <span className="text-tinta-3 text-[0.75rem]">—</span>
                            )}
                          </td>

                          <td className="text-right whitespace-nowrap">
                            <div className="flex items-center justify-end gap-1.5">
                              {/* Botón suspender / reactivar (solo para Clientes) */}
                              {esCliente && (
                                <>
                                  {estaSuspendido ? (
                                    <button
                                      type="button"
                                      onClick={() => setUsuarioReactivar(u)}
                                      className="boton boton-secundario !py-1 !px-2.5 !text-[0.75rem] text-exito hover:border-exito"
                                      title="Reactivar acceso a la plataforma"
                                    >
                                      <RotateCcw size={13} />
                                      Reactivar
                                    </button>
                                  ) : (
                                    <button
                                      type="button"
                                      onClick={() => setUsuarioSuspender(u)}
                                      className="boton boton-fantasma !py-1 !px-2.5 !text-[0.75rem] text-coral hover:bg-coral-suave/30"
                                      title="Suspender temporalmente por gastos comunes pendientes"
                                    >
                                      <Ban size={13} />
                                      Suspender
                                    </button>
                                  )}
                                </>
                              )}

                              {/* Historial de suspensiones */}
                              <button
                                type="button"
                                onClick={() => setUsuarioHistorial(u)}
                                className="boton boton-fantasma !p-1.5 !text-tinta-2 hover:!text-tinta"
                                title="Ver historial de suspensiones y notificaciones"
                              >
                                <History size={15} />
                              </button>
                            </div>
                          </td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              </div>

              {/* Celular y tablet pequeña: lista en tarjetas */}
              <ul className="lg:hidden divide-y divide-linea">
                {filtrados.map((u) => {
                  const esCliente = u.rol_nombre === "Cliente";
                  const estaSuspendido = u.suspendido;

                  return (
                    <li
                      key={u.id_usuario}
                      className={`p-4 space-y-3 ${estaSuspendido ? "bg-coral-suave/15" : ""}`}
                    >
                      <div className="flex items-start justify-between gap-2">
                        <div className="flex items-center gap-2.5 min-w-0">
                          <span
                            className={`arco grid place-items-center w-8 h-9 shrink-0 text-[0.8125rem] font-semibold ${
                              estaSuspendido ? "bg-coral-suave text-coral-tinta" : "bg-papel-2 text-tinta-2"
                            }`}
                          >
                            {u.nombre.trim().charAt(0).toUpperCase()}
                          </span>
                          <div className="min-w-0">
                            <p className="font-semibold text-tinta truncate">{u.nombre}</p>
                            <p className="text-[0.75rem] text-tinta-2 truncate">{u.correo}</p>
                          </div>
                        </div>

                        <span className={`insignia insignia-sin-punto shrink-0 ${CLASE_ROL[u.rol_nombre] ?? "insignia-cerrado"}`}>
                          {u.rol_nombre}
                        </span>
                      </div>

                      <div className="grid grid-cols-2 gap-2 text-[0.75rem] pt-1">
                        <div>
                          <span className="text-tinta-3 block">Edificio</span>
                          <span className="font-medium text-tinta">{u.comunidad || "Edificio Central"}</span>
                        </div>
                        <div>
                          <span className="text-tinta-3 block">Estado cuenta</span>
                          {estaSuspendido ? (
                            <span className="text-coral font-semibold flex items-center gap-1 mt-0.5">
                              <Ban size={12} /> Suspendida
                            </span>
                          ) : (
                            <span className="text-exito font-semibold flex items-center gap-1 mt-0.5">
                              <CheckCircle size={12} /> Activa
                            </span>
                          )}
                        </div>
                      </div>

                      {estaSuspendido && u.motivo_suspension && (
                        <p className="text-[0.75rem] text-coral-tinta bg-coral-suave/30 p-2 rounded-lg">
                          <strong>Motivo:</strong> {u.motivo_suspension}
                        </p>
                      )}

                      <div className="flex items-center justify-between gap-2 pt-1 border-t border-linea">
                        {conexion(u)}

                        <div className="flex items-center gap-2">
                          <button
                            type="button"
                            onClick={() => setUsuarioHistorial(u)}
                            className="boton boton-fantasma !py-1 !px-2 !text-[0.75rem]"
                          >
                            <History size={13} /> Historial
                          </button>

                          {esCliente && (
                            <>
                              {estaSuspendido ? (
                                <button
                                  type="button"
                                  onClick={() => setUsuarioReactivar(u)}
                                  className="boton boton-primario !py-1 !px-2.5 !text-[0.75rem]"
                                >
                                  <RotateCcw size={13} /> Reactivar
                                </button>
                              ) : (
                                <button
                                  type="button"
                                  onClick={() => setUsuarioSuspender(u)}
                                  className="boton bg-coral text-blanco !py-1 !px-2.5 !text-[0.75rem]"
                                >
                                  <Ban size={13} /> Suspender
                                </button>
                              )}
                            </>
                          )}
                        </div>
                      </div>
                    </li>
                  );
                })}
              </ul>
            </>
          )}
        </div>

        <p className="flex items-center gap-2 text-[0.8125rem] text-tinta-3">
          <MailCheck size={15} /> Las suspensiones notifican automáticamente al residente por correo electrónico y preservan intactos todos sus tickets y conversaciones.
        </p>
      </div>

      {/* Modales funcionales */}
      <ModalAgregarUsuario
        abierto={modalCrearAbierto}
        onClose={() => setModalCrearAbierto(false)}
        onUsuarioCreado={handleUsuarioCreado}
      />

      <ModalSuspender
        usuario={usuarioSuspender}
        abierto={Boolean(usuarioSuspender)}
        onClose={() => setUsuarioSuspender(null)}
        onExito={cargarUsuarios}
      />

      <ModalReactivar
        usuario={usuarioReactivar}
        abierto={Boolean(usuarioReactivar)}
        onClose={() => setUsuarioReactivar(null)}
        onExito={cargarUsuarios}
      />

      <ModalHistorial
        usuario={usuarioHistorial}
        abierto={Boolean(usuarioHistorial)}
        onClose={() => setUsuarioHistorial(null)}
        onActualizarLista={cargarUsuarios}
      />
    </div>
  );
};
