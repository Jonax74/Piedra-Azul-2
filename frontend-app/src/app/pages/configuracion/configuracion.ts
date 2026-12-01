import { ChangeDetectorRef, Component, inject } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { ConfiguracionService } from '../../core/services/configuracion.service';

@Component({
  imports: [FormsModule],
  selector: 'app-configuracion',
  styleUrl: './configuracion.scss',
  templateUrl: './configuracion.html',
})
export class Configuracion {
  private readonly configuracionService = inject(ConfiguracionService);
  private readonly changeDetector = inject(ChangeDetectorRef);
  bookingWeeks = 4;
  lastSavedWeeks = 4;
  cancellationHours = 48;
  lastSavedCancellationHours = 48;
  autonomousBooking = true;
  automaticConfirmation = true;
  isLoading = true;
  isSaving = false;
  feedback = '';
  fieldError = '';
  cancellationHoursError = '';

  ngOnInit(): void {
    this.configuracionService.getConfiguracion().subscribe({
      next: (configuracion) => {
        this.bookingWeeks = configuracion.semanas_agendamiento;
        this.lastSavedWeeks = this.bookingWeeks;
        this.cancellationHours = configuracion.horas_cancelacion;
        this.lastSavedCancellationHours = this.cancellationHours;
        this.autonomousBooking = configuracion.activo;
        this.isLoading = false;
        this.changeDetector.markForCheck();
      },
      error: () => {
        this.feedback = 'No se pudo cargar la configuración actual. Puedes definir las semanas y guardar un nuevo valor.';
        this.isLoading = false;
        this.changeDetector.markForCheck();
      },
    });
  }

  guardar(): void {
    if (
      !Number.isInteger(this.bookingWeeks)
      || this.bookingWeeks < 1
      || this.bookingWeeks > 52
    ) {
      this.fieldError = 'Usa un número entero entre 1 y 52.';
      this.cancellationHoursError = '';
      this.feedback = '';
      return;
    }

    if (
      !Number.isInteger(this.cancellationHours)
      || this.cancellationHours < 1
      || this.cancellationHours > 720
    ) {
      this.fieldError = '';
      this.cancellationHoursError = 'Usa un número entero entre 1 y 720.';
      this.feedback = '';
      return;
    }

    this.fieldError = '';
    this.cancellationHoursError = '';
    this.isSaving = true;
    this.feedback = '';
    this.configuracionService.actualizarConfiguracion({
      semanas_agendamiento: this.bookingWeeks,
      horas_cancelacion: this.cancellationHours,
      activo: this.autonomousBooking,
    }).subscribe({
      next: () => {
        this.lastSavedWeeks = this.bookingWeeks;
        this.lastSavedCancellationHours = this.cancellationHours;
        this.feedback = 'Configuración guardada correctamente.';
        this.isSaving = false;
        this.changeDetector.markForCheck();
      },
      error: () => {
        this.feedback = 'No fue posible guardar la configuración. Verifica tus permisos de administrador.';
        this.isSaving = false;
        this.changeDetector.markForCheck();
      },
    });
  }
}
