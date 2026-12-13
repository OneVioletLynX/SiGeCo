// "Quitar carrera" a un alumno — compartido por la ficha y el paso Académico
// de la edición. La regla la decide el backend (DELETE
// /api/carreras-cursadas/<alumno>/<carrera>/, decisión "mixto" 2026-09-29):
//   - sin pagos de esa carrera → se elimina la cursada con sus cuotas
//   - con pagos → queda dada de baja (historial intacto) y se anulan las
//     cuotas pendientes a futuro y la inscripción impaga; la deuda vencida se mantiene
// Devuelve la respuesta del backend ({resultado, mensaje}) o null si se canceló/falló.
window.quitarCarrera = async function (alumnoId, carreraId, carreraNombre) {
  const API = window.API_BASE + "/api";
  const ok = await showConfirm(
    `Vas a quitarle ${carreraNombre} a este alumno. Si nunca pagó nada de esa carrera, se borra ` +
    `junto con sus cuotas. Si tiene pagos, queda dada de baja en su historial y se anulan ` +
    `las cuotas pendientes a futuro y la inscripción si no está paga; la deuda vencida se mantiene.`,
    "Quitar carrera",
    { aceptar: "Quitar carrera" }
  );
  if (!ok) return null;

  const resp = await authFetch(`${API}/carreras-cursadas/${alumnoId}/${carreraId}/`, { method: "DELETE" });
  if (!resp) return null;
  const data = await resp.json().catch(() => ({}));
  if (!resp.ok) {
    showAlert(data.error || data.detail || "No se pudo quitar la carrera.", "error");
    return null;
  }
  showAlert(data.mensaje || "Carrera quitada.", "success");
  return data;
};
