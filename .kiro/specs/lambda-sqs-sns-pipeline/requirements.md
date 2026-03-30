# Requirements Document

## Introduction

Este feature define una arquitectura orientada a eventos en AWS usando CloudFormation. Una función Lambda en Python envía un mensaje de prueba a una cola SQS estándar (Source Queue). Esa cola tiene una suscripción a un topic SNS que reenvía el mensaje. Una segunda cola SQS estándar (Destination Queue) está suscrita al topic SNS y recibe el mensaje final. El objetivo es validar el flujo completo de extremo a extremo.

## Glossary

- **Pipeline**: El conjunto de recursos AWS que conforman el flujo de eventos: Lambda → Source_Queue → SNS_Topic → Destination_Queue.
- **Lambda_Function**: Función AWS Lambda escrita en Python que inicia el flujo enviando un mensaje a la Source_Queue.
- **Source_Queue**: Cola SQS estándar que recibe el mensaje inicial de la Lambda_Function y tiene configurada una notificación hacia el SNS_Topic.
- **SNS_Topic**: Topic de Amazon SNS que recibe notificaciones desde la Source_Queue y las distribuye a sus suscriptores.
- **Destination_Queue**: Cola SQS estándar suscrita al SNS_Topic que recibe el mensaje final del flujo.
- **CloudFormation_Stack**: Plantilla de AWS CloudFormation que define y despliega todos los recursos del Pipeline.
- **Message**: Carga útil JSON de prueba enviada por la Lambda_Function para validar el flujo completo.
- **Dead_Letter_Queue**: Cola SQS estándar que recibe mensajes que no pudieron ser procesados correctamente después del número máximo de reintentos.

---

## Requirements

### Requirement 1: Definición de infraestructura como código

**User Story:** Como desarrollador, quiero que todos los recursos AWS estén definidos en una plantilla CloudFormation, para poder desplegar y destruir el entorno de forma reproducible.

#### Acceptance Criteria

1. THE CloudFormation_Stack SHALL definir todos los recursos del Pipeline: Lambda_Function, Source_Queue, SNS_Topic y Destination_Queue en un único template.
2. THE CloudFormation_Stack SHALL exportar como outputs los ARNs y URLs de la Source_Queue, el SNS_Topic y la Destination_Queue.
3. WHEN el CloudFormation_Stack es desplegado, THE CloudFormation_Stack SHALL crear todos los recursos del Pipeline sin errores.
4. IF el CloudFormation_Stack es eliminado, THEN THE CloudFormation_Stack SHALL eliminar todos los recursos del Pipeline asociados.

---

### Requirement 2: Función Lambda que inicia el flujo

**User Story:** Como desarrollador, quiero una función Lambda en Python que envíe un mensaje de prueba a la Source_Queue, para poder iniciar el flujo de eventos manualmente.

#### Acceptance Criteria

1. THE Lambda_Function SHALL estar implementada en Python 3.12.
2. WHEN la Lambda_Function es invocada, THE Lambda_Function SHALL enviar un Message en formato JSON a la Source_Queue.
3. THE Lambda_Function SHALL incluir en el Message un campo `timestamp` con la fecha y hora de invocación en formato ISO 8601.
4. THE Lambda_Function SHALL incluir en el Message un campo `source` con el valor `"lambda-trigger"`.
5. IF la Lambda_Function no puede enviar el Message a la Source_Queue, THEN THE Lambda_Function SHALL retornar un objeto de error con el código HTTP 500 y una descripción del fallo.
6. WHEN la Lambda_Function envía el Message exitosamente, THE Lambda_Function SHALL retornar un objeto de respuesta con el código HTTP 200 y el MessageId retornado por SQS.
7. THE Lambda_Function SHALL tener asignado un IAM Role con permisos mínimos necesarios: únicamente `sqs:SendMessage` sobre la Source_Queue.

---

### Requirement 3: Source Queue recibe el mensaje y notifica al SNS Topic

**User Story:** Como desarrollador, quiero que la Source_Queue notifique al SNS_Topic cuando recibe un mensaje, para propagar el evento hacia los suscriptores.

#### Acceptance Criteria

1. THE Source_Queue SHALL ser una cola SQS estándar (no FIFO).
2. THE Source_Queue SHALL tener configurada una política de acceso que permita al SNS_Topic enviar mensajes a la Source_Queue.
3. WHEN un Message es recibido en la Source_Queue, THE Source_Queue SHALL entregar el Message al SNS_Topic mediante una notificación SQS-to-SNS.
4. THE Source_Queue SHALL tener configurada una Dead_Letter_Queue con un `maxReceiveCount` de 3.
5. IF un Message no puede ser entregado al SNS_Topic después de 3 intentos, THEN THE Source_Queue SHALL mover el Message a la Dead_Letter_Queue.

> Nota: La integración Source_Queue → SNS_Topic se implementa mediante una suscripción SNS con protocolo SQS, donde la Source_Queue actúa como productor y el SNS_Topic como destino de la notificación. En la práctica, la Lambda envía a la Source_Queue y el SNS_Topic es notificado directamente por la Lambda o la Source_Queue actúa como trigger. Ver Requirement 5 para la aclaración del flujo exacto.

---

### Requirement 4: SNS Topic distribuye el mensaje a la Destination Queue

**User Story:** Como desarrollador, quiero que el SNS_Topic distribuya el mensaje recibido a la Destination_Queue, para que el consumidor final pueda procesarlo.

#### Acceptance Criteria

1. THE SNS_Topic SHALL tener una suscripción activa hacia la Destination_Queue con protocolo `sqs`.
2. WHEN el SNS_Topic recibe una notificación, THE SNS_Topic SHALL entregar el mensaje a la Destination_Queue.
3. THE Destination_Queue SHALL tener configurada una política de acceso que permita al SNS_Topic enviar mensajes.
4. THE Destination_Queue SHALL ser una cola SQS estándar (no FIFO).
5. THE Destination_Queue SHALL tener configurada una Dead_Letter_Queue con un `maxReceiveCount` de 3.

---

### Requirement 5: Flujo completo de extremo a extremo

**User Story:** Como desarrollador, quiero validar que el mensaje enviado por la Lambda llegue a la Destination_Queue pasando por el SNS_Topic, para confirmar que la arquitectura orientada a eventos funciona correctamente.

#### Acceptance Criteria

1. WHEN la Lambda_Function es invocada, THE Pipeline SHALL entregar el Message a la Destination_Queue en un tiempo máximo de 60 segundos.
2. THE Pipeline SHALL preservar el contenido del Message original a lo largo de todo el flujo Lambda_Function → Source_Queue → SNS_Topic → Destination_Queue.
3. WHEN el Message es recibido en la Destination_Queue, THE Destination_Queue SHALL contener el campo `source` con el valor `"lambda-trigger"` dentro del cuerpo del mensaje SNS.
4. THE Lambda_Function SHALL tener como variable de entorno la URL de la Source_Queue, inyectada por el CloudFormation_Stack en tiempo de despliegue.
5. THE CloudFormation_Stack SHALL configurar todos los permisos IAM y políticas de recursos necesarios para que el flujo funcione sin intervención manual adicional.
