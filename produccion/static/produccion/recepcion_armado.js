document.addEventListener("DOMContentLoaded", () => {
    const selector = document.getElementById("id_asignacion")
        || document.getElementById("id_recepcion");
    if (!selector) {
        return;
    }

    const resumen = document.querySelectorAll("[data-resumen-armado]");
    const calidad = document.getElementById("id_calidad");

    function actualizarResumen(cambioEntrega) {
        const opcion = selector.selectedOptions[0];

        for (const campo of resumen) {
            campo.textContent = opcion?.dataset[campo.dataset.resumenArmado] ?? "—";
        }

        if (calidad && (cambioEntrega || !calidad.value)) {
            calidad.value = opcion?.dataset.calidad ?? "";
        }
    }

    selector.addEventListener("change", () => actualizarResumen(true));
    actualizarResumen(false);
});