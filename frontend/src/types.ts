export interface Usuario {
  id_usuario: number;
  nombre: string;
  apellido: string;
  correo: string;
  rol_id: number;
  rol_nombre: "Administrador" | "Ejecutivo" | "Cliente";
  suspendido?: boolean;
  comunidad?: string;
  departamento?: string;
}

export interface UsuarioAdmin {
  id_usuario: number;
  nombre: string;
  nombre_pila?: string;
  apellido?: string;
  correo: string;
  rol_id: number;
  rol_nombre: string;
  fecha_registro: string;
  cuenta_activada?: boolean;
  ultima_conexion: string;
  online: boolean;
  suspendido: boolean;
  motivo_suspension?: string | null;
  fecha_suspension?: string | null;
  fecha_reactivacion?: string | null;
  admin_suspension_id?: number | null;
  admin_suspension_nombre?: string | null;
  comunidad: string;
  departamento?: string | null;
  estado_gastos_comunes: string;
  ultimo_email_estado?: string | null;
  ultimo_email_error?: string | null;
}

export interface EventoHistorialSuspension {
  id_suspension: number;
  accion: "SUSPENSION" | "REACTIVACION" | "REINTENTO_NOTIFICACION";
  motivo: string;
  fecha: string;
  email_enviado: boolean;
  email_estado: string;
  email_error?: string | null;
  admin_id: number;
  admin_nombre: string;
}

export interface Fuente {
  id_fragmento: number;
  similitud: number;
  extracto: string;
}

export interface Mensaje {
  id: string;
  emisor: "user" | "bot";
  texto: string;
  hora: string;
  nivelConfianza?: "ALTA" | "MEDIA" | "BAJA";
  scoreMaximo?: number;
  escalarEjecutivo?: boolean;
  fuentes?: Fuente[];
}

export interface ConversacionResumen {
  id_conversacion: number;
  fecha_inicio: string;
  fecha_ultimo_mensaje?: string;
  fecha_fin: string | null;
  calificacion: number | null;
  escalada: boolean;
  finalizada: boolean;
  titulo: string;
  primer_mensaje: string;
  total_mensajes: number;
}

export interface ConversacionDetalle {
  id_conversacion: number;
  cliente_id: number;
  cliente_nombre: string;
  cliente_correo: string;
  fecha_inicio: string;
  fecha_fin: string | null;
  calificacion: number | null;
  escalada: boolean;
  finalizada: boolean;
  titulo: string;
}