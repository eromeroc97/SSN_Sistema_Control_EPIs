# Bloque A · Gateway de obra en Kubernetes

Las cámaras (un **CronJob**) envían cada minuto una foto por zona al **gateway**.
El gateway tiene **3 réplicas** detrás de un **Service** y sube cada foto a S3, en `fotos/{zona}/{fecha}.jpg`.
A partir de ahí, la Lambda de B hace el resto.

```
CronJob epis-camaras ──POST /foto──▶ Service epis-gateway ──▶ 3 pods gateway ──▶ S3
```

## Qué hay en cada carpeta

| Carpeta | Contenido |
|---|---|
| `gateway/` | App Flask: `POST /foto`, `GET /health` (liveness) y `GET /ready` (readiness: comprueba el acceso a S3) |
| `camaras/` | Script que simula las cámaras. Las fotos de prueba van en `camaras/fotos/` |
| `k8s/` | Manifiestos (Deployment, Service, PodDisruptionBudget y CronJob) y script de despliegue |
| `infra/main.tf` | Provider, LabRole y nombres comunes de todos los recursos |

## Desplegar (Windows, PowerShell, desde la raíz del repo)

```powershell
minikube start

# A) Sin AWS, para probar solo Kubernetes (no sube nada a S3):
powershell -ExecutionPolicy Bypass -File k8s\desplegar.ps1 -ModoPrueba

# B) Modo real. Antes: Learner Lab arrancado, credenciales en ~/.aws/credentials
#    y "terraform apply" hecho en infra/ (con el bucket de C ya creado):
powershell -ExecutionPolicy Bypass -File k8s\desplegar.ps1
```

> Las credenciales del Learner Lab caducan cada vez que se cierra el laboratorio. Al empezar cada sesión hay que actualizar `~/.aws/credentials` y volver a ejecutar el script.

## Comprobar que funciona

```powershell
kubectl get pods                                # 3 pods gateway en Running y 1/1 Ready
kubectl get cronjob,jobs                        # aparece un job nuevo cada minuto
kubectl logs -l app=epis-gateway -f --prefix    # qué pod sube cada foto
kubectl logs job/<nombre-del-job>               # [OK] andamios: ... (atendido por epis-gateway-xxxx)
```

## Demostración de alta disponibilidad (para el vídeo)

1. **Un pod se cae y Kubernetes lo recupera solo**
   ```powershell
   kubectl get pods -l app=epis-gateway -w          # en una terminal
   kubectl delete pod <uno-de-los-pods>             # en otra
   ```
   Aparece un pod nuevo enseguida y las fotos siguen llegando, porque las atienden los otros dos.

2. **Actualización sin cortes (rolling update)**
   ```powershell
   kubectl rollout restart deployment/epis-gateway
   kubectl rollout status deployment/epis-gateway
   ```
   Con `maxUnavailable: 0`, nunca hay menos de 3 pods listos.

3. **Reparto de carga**: en los logs de las cámaras se ve que distintas fotos las atienden pods distintos.

4. **Probar el gateway a mano** desde fuera del clúster:
   ```powershell
   minikube service epis-gateway --url              # p. ej. http://127.0.0.1:54321
   curl.exe -F zona=andamios -F "imagen=@foto.jpg" http://127.0.0.1:54321/foto
   ```

## Borrar todo

```powershell
kubectl delete -f k8s\
kubectl delete secret aws-credentials; kubectl delete configmap epis-config
```
