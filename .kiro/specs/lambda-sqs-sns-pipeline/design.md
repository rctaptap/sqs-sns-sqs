# Design Document: lambda-sqs-sns-pipeline

## Overview

Este documento describe el diseño técnico de una arquitectura orientada a eventos en AWS, desplegada completamente mediante CloudFormation. El objetivo es validar un flujo de mensajería de extremo a extremo donde una función Lambda inicia el flujo y un mensaje llega a una cola SQS de destino pasando por un topic SNS.

### Aclaración arquitectónica crítica

Los requerimientos describen el flujo como `Lambda → Source_Queue → SNS_Topic → Destination_Queue`. Sin embargo, **SQS no puede publicar mensajes a SNS de forma nativa**. SQS es un consumidor pasivo; no tiene capacidad de "push" hacia otros servicios.

El flujo correcto que satisface la intención del usuario es:

```
Lambda_Trigger → Source_Queue → Lambda_Processor (ESM) → SNS_Topic → Destination_Queue
```

Donde:
- `Lambda_Trigger`: función Lambda invocada manualmente que envía el mensaje a la Source_Queue.
- `Source_Queue`: cola SQS estándar que actúa como buffer de entrada.
- `Lambda_Processor`: segunda función Lambda con un **Event Source Mapping (ESM)** sobre la Source_Queue. Se activa automáticamente cuando hay mensajes en la cola y los publica al SNS_Topic.
- `SNS_Topic`: topic SNS que distribuye el mensaje a sus suscriptores.
- `Destination_Queue`: cola SQS estándar suscrita al SNS_Topic que recibe el mensaje final.

Este diseño preserva la Source_Queue como parte del flujo (tal como el usuario confirmó) y resuelve la limitación técnica de SQS→SNS mediante una Lambda intermediaria.

---

## Architecture

### Diagrama de flujo

```mermaid
flowchart LR
    A[Invocación manual] --> B[Lambda_Trigger\nPython 3.12]
    B -->|sqs:SendMessage| C[Source_Queue\nSQS Standard]
    C -->|Event Source Mapping| D[Lambda_Processor\nPython 3.12]
    D -->|sns:Publish| E[SNS_Topic]
    E -->|SQS subscription| F[Destination_Queue\nSQS Standard]

    C -->|maxReceiveCount=3| G[Source_DLQ]
    F -->|maxReceiveCount=3| H[Destination_DLQ]
```

### Recursos AWS

| Recurso | Tipo | Descripción |
|---|---|---|
| `LambdaTrigger` | `AWS::Lambda::Function` | Inicia el flujo enviando un mensaje a Source_Queue |
| `LambdaProcessor` | `AWS::Lambda::Function` | Consume Source_Queue y publica al SNS_Topic |
| `SourceQueue` | `AWS::SQS::Queue` | Cola de entrada estándar |
| `SourceDLQ` | `AWS::SQS::Queue` | Dead-letter queue de SourceQueue |
| `SnsTopic` | `AWS::SNS::Topic` | Topic que distribuye mensajes |
| `DestinationQueue` | `AWS::SQS::Queue` | Cola de salida estándar |
| `DestinationDLQ` | `AWS::SQS::Queue` | Dead-letter queue de DestinationQueue |
| `SnsSubscription` | `AWS::SNS::Subscription` | Suscripción SNS→SQS hacia DestinationQueue |
| `LambdaProcessorESM` | `AWS::Lambda::EventSourceMapping` | Trigger ESM de SourceQueue hacia LambdaProcessor |

### IAM Roles y permisos

- `LambdaTriggerRole`: `sqs:SendMessage` sobre `SourceQueue`.
- `LambdaProcessorRole`: `sqs:ReceiveMessage`, `sqs:DeleteMessage`, `sqs:GetQueueAttributes` sobre `SourceQueue`; `sns:Publish` sobre `SnsTopic`.

---

## Components and Interfaces

### Lambda_Trigger

- Runtime: Python 3.12
- Handler: `trigger.handler`
- Variables de entorno: `SOURCE_QUEUE_URL` (inyectada por CloudFormation)
- Entrada: cualquier evento de invocación (el payload se ignora)
- Salida: objeto JSON con `statusCode` (200 o 500) y `body`

```python
# Contrato de respuesta exitosa
{
  "statusCode": 200,
  "body": {
    "messageId": "<SQS MessageId>",
    "message": "Message sent successfully"
  }
}

# Contrato de respuesta de error
{
  "statusCode": 500,
  "body": {
    "error": "<descripción del fallo>"
  }
}
```

### Lambda_Processor

- Runtime: Python 3.12
- Handler: `processor.handler`
- Variables de entorno: `SNS_TOPIC_ARN` (inyectada por CloudFormation)
- Entrada: evento SQS con uno o más registros (`Records`)
- Comportamiento: por cada registro, extrae el body y lo publica al SNS_Topic
- Salida: ninguna (éxito implícito); en caso de error lanza excepción para que SQS reintente

### Source_Queue

- Tipo: SQS Standard
- `VisibilityTimeout`: 30 segundos (mayor que el timeout de Lambda_Processor)
- `RedrivePolicy`: `maxReceiveCount=3`, `deadLetterTargetArn` → SourceDLQ

### Destination_Queue

- Tipo: SQS Standard
- `RedrivePolicy`: `maxReceiveCount=3`, `deadLetterTargetArn` → DestinationDLQ
- Política de acceso: permite `sqs:SendMessage` desde el SNS_Topic

### SNS_Topic

- Tipo: SNS Standard
- Suscripción: protocolo `sqs`, endpoint `DestinationQueue ARN`
- `RawMessageDelivery`: `false` (el mensaje llega envuelto en el envelope SNS, que contiene el body original)

### Event Source Mapping

- `EventSourceArn`: `SourceQueue ARN`
- `FunctionName`: `LambdaProcessor`
- `BatchSize`: 1 (simplifica el procesamiento y el manejo de errores)
- `Enabled`: `true`

---

## Data Models

### Mensaje enviado por Lambda_Trigger a Source_Queue

```json
{
  "source": "lambda-trigger",
  "timestamp": "2024-01-15T10:30:00.000Z",
  "payload": {}
}
```

### Mensaje recibido por Lambda_Processor desde Source_Queue (evento SQS)

```json
{
  "Records": [
    {
      "messageId": "abc123",
      "body": "{\"source\": \"lambda-trigger\", \"timestamp\": \"...\", \"payload\": {}}",
      "attributes": { ... }
    }
  ]
}
```

### Mensaje publicado por Lambda_Processor al SNS_Topic

El body del mensaje SQS se publica directamente como `Message` en SNS:

```json
{
  "source": "lambda-trigger",
  "timestamp": "2024-01-15T10:30:00.000Z",
  "payload": {}
}
```

### Mensaje recibido en Destination_Queue (envelope SNS)

SNS envuelve el mensaje en su propio envelope:

```json
{
  "Type": "Notification",
  "MessageId": "...",
  "TopicArn": "arn:aws:sns:...",
  "Message": "{\"source\": \"lambda-trigger\", \"timestamp\": \"...\", \"payload\": {}}",
  "Timestamp": "...",
  "SignatureVersion": "1",
  "Signature": "...",
  "SigningCertURL": "...",
  "UnsubscribeURL": "..."
}
```

El campo `Message` contiene el JSON original serializado como string. Para recuperar el campo `source`, el consumidor debe parsear `Message`.

### CloudFormation Outputs

| Output Key | Valor | Descripción |
|---|---|---|
| `SourceQueueUrl` | URL de SourceQueue | Para uso en Lambda_Trigger |
| `SourceQueueArn` | ARN de SourceQueue | Para referencias internas |
| `SnsTopicArn` | ARN de SnsTopic | Para uso en Lambda_Processor |
| `DestinationQueueUrl` | URL de DestinationQueue | Para validación del flujo |
| `DestinationQueueArn` | ARN de DestinationQueue | Para referencias internas |


---

## Correctness Properties

*A property is a characteristic or behavior that should hold true across all valid executions of a system — essentially, a formal statement about what the system should do. Properties serve as the bridge between human-readable specifications and machine-verifiable correctness guarantees.*

### Property 1: Mensaje enviado contiene campos obligatorios válidos

*For any* invocación de `Lambda_Trigger`, el mensaje enviado a `Source_Queue` debe ser un JSON válido que contenga el campo `source` con el valor exacto `"lambda-trigger"` y el campo `timestamp` con un valor en formato ISO 8601.

**Validates: Requirements 2.2, 2.3, 2.4**

### Property 2: Respuesta exitosa contiene el MessageId de SQS

*For any* invocación de `Lambda_Trigger` donde el cliente SQS retorna un `MessageId`, la respuesta de la función debe tener `statusCode` igual a `200` y el `body` debe contener ese mismo `MessageId`.

**Validates: Requirements 2.6**

### Property 3: Lambda_Processor preserva el contenido del mensaje

*For any* evento SQS recibido por `Lambda_Processor` con un body de mensaje válido, el mensaje publicado al `SNS_Topic` debe contener exactamente el mismo body, sin modificaciones ni pérdida de campos.

**Validates: Requirements 3.3, 5.2**

---

## Error Handling

### Lambda_Trigger

- Si `boto3` lanza cualquier excepción al llamar a `sqs.send_message`, la función captura la excepción y retorna `{"statusCode": 500, "body": {"error": str(e)}}`.
- La variable de entorno `SOURCE_QUEUE_URL` debe estar presente; si no lo está, la función fallará en tiempo de ejecución con un `KeyError`. CloudFormation garantiza su inyección en despliegue.

### Lambda_Processor

- Si `sns.publish` falla, la función debe lanzar la excepción (no capturarla silenciosamente) para que el ESM de SQS reintente el mensaje.
- Después de `maxReceiveCount=3` fallos, SQS mueve el mensaje a `SourceDLQ`.
- El `BatchSize=1` garantiza que un fallo en un mensaje no afecte a otros mensajes del batch.

### Dead Letter Queues

- `SourceDLQ`: recibe mensajes que `Lambda_Processor` no pudo procesar tras 3 intentos.
- `DestinationDLQ`: recibe mensajes que SNS no pudo entregar a `DestinationQueue` tras 3 intentos (comportamiento nativo de SQS).

### Permisos IAM

- Si `LambdaTrigger` no tiene `sqs:SendMessage`, AWS retorna `AccessDenied` → la función retorna HTTP 500.
- Si `LambdaProcessor` no tiene `sns:Publish`, la excepción se propaga y SQS reintenta.

---

## Testing Strategy

### Enfoque dual: unit tests + property-based tests

Ambos tipos son complementarios y necesarios:

- **Unit tests**: verifican ejemplos concretos, casos borde y la estructura del template CloudFormation.
- **Property tests**: verifican propiedades universales sobre rangos de inputs generados aleatoriamente.

### Unit Tests

**Validación estructural del template CloudFormation** (cubre Requirements 1.1, 1.2, 2.1, 2.7, 3.1, 3.2, 3.4, 4.1, 4.3, 4.4, 4.5, 5.4):

- El template define los tipos de recursos: `AWS::Lambda::Function` (×2), `AWS::SQS::Queue` (×4), `AWS::SNS::Topic`, `AWS::SNS::Subscription`, `AWS::Lambda::EventSourceMapping`.
- Los Outputs incluyen: `SourceQueueUrl`, `SourceQueueArn`, `SnsTopicArn`, `DestinationQueueUrl`, `DestinationQueueArn`.
- `LambdaTrigger` tiene `Runtime: python3.12`.
- `LambdaTrigger` tiene `Environment.Variables.SOURCE_QUEUE_URL` definida.
- `LambdaProcessor` tiene `Environment.Variables.SNS_TOPIC_ARN` definida.
- El IAM Role de `LambdaTrigger` contiene únicamente `sqs:SendMessage`.
- `SourceQueue` y `DestinationQueue` no tienen `FifoQueue: true`.
- `SourceQueue` y `DestinationQueue` tienen `RedrivePolicy` con `maxReceiveCount: 3`.
- La `QueuePolicy` de `DestinationQueue` permite `sqs:SendMessage` desde el SNS_Topic.
- La `SNS::Subscription` tiene `Protocol: sqs`.

**Casos borde de Lambda_Trigger**:

- Cuando el cliente SQS lanza una excepción, la respuesta tiene `statusCode=500` y el campo `error` en el body.

### Property-Based Tests

Librería recomendada: **`hypothesis`** (Python).

Configuración mínima: `@settings(max_examples=100)` por propiedad.

**Property 1: Mensaje enviado contiene campos obligatorios válidos**

```python
# Feature: lambda-sqs-sns-pipeline, Property 1: mensaje enviado contiene campos obligatorios válidos
@given(st.none())  # cualquier invocación
@settings(max_examples=100)
def test_trigger_message_has_required_fields(event):
    # Mockear sqs.send_message, invocar handler, capturar el body enviado
    # Verificar: json.loads(body) tiene "source"=="lambda-trigger"
    # Verificar: "timestamp" parseable como ISO 8601
    ...
```

**Property 2: Respuesta exitosa contiene el MessageId de SQS**

```python
# Feature: lambda-sqs-sns-pipeline, Property 2: respuesta exitosa contiene el MessageId de SQS
@given(st.text(min_size=1))  # cualquier MessageId retornado por SQS
@settings(max_examples=100)
def test_trigger_success_response_contains_message_id(message_id):
    # Mockear sqs.send_message para retornar {"MessageId": message_id}
    # Invocar handler, verificar statusCode==200 y body["messageId"]==message_id
    ...
```

**Property 3: Lambda_Processor preserva el contenido del mensaje**

```python
# Feature: lambda-sqs-sns-pipeline, Property 3: Lambda_Processor preserva el contenido del mensaje
@given(st.dictionaries(st.text(), st.text()))  # cualquier body de mensaje
@settings(max_examples=100)
def test_processor_preserves_message_body(message_body):
    # Construir evento SQS con body=json.dumps(message_body)
    # Mockear sns.publish, invocar handler
    # Verificar que el Message publicado a SNS == json.dumps(message_body)
    ...
```

### Cobertura esperada

| Tipo | Qué cubre |
|---|---|
| Unit tests de template | Estructura CloudFormation, permisos IAM, configuración de recursos |
| Unit test de error | Manejo de excepción SQS en Lambda_Trigger |
| Property 1 | Formato y campos del mensaje generado por Lambda_Trigger |
| Property 2 | Contrato de respuesta exitosa de Lambda_Trigger |
| Property 3 | Preservación del mensaje en Lambda_Processor |
