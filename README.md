# Lambda SQS SNS Pipeline

Arquitectura orientada a eventos en AWS que implementa un pipeline de mensajería de extremo a extremo usando Lambda, SQS y SNS, desplegada completamente con CloudFormation.

## Arquitectura

```
Invocación Manual
      │
      ▼
┌─────────────────┐     sqs:SendMessage     ┌─────────────────┐     ESM (BatchSize=1)    ┌─────────────────┐
│  LambdaTrigger  │ ──────────────────────► │   SourceQueue   │ ───────────────────────► │ LambdaProcessor │
│  (Python 3.12)  │                         │  (SQS Standard) │                          │  (Python 3.12)  │
└─────────────────┘                         └─────────────────┘                          └────────┬────────┘
                                                     │                                            │
                                                     │ maxReceiveCount=3                          │ sns:Publish
                                                     ▼                                            ▼
                                            ┌─────────────────┐                         ┌─────────────────┐
                                            │    SourceDLQ    │                         │    SNSTopic     │
                                            │      (DLQ)      │                         │ (SNS Standard)  │
                                            └─────────────────┘                         └────────┬────────┘
                                                                                                  │
                                                                                    SQS Subscription
                                                                                                  │
                                                                                                  ▼
                                                                                ┌─────────────────────────────┐
                                                                                │     DestinationQueue        │
                                                                                │      (SQS Standard)         │
                                                                                └──────────────┬──────────────┘
                                                                                               │
                                                                                               │ maxReceiveCount=3
                                                                                               ▼
                                                                                ┌─────────────────────────────┐
                                                                                │      DestinationDLQ         │
                                                                                │           (DLQ)             │
                                                                                └─────────────────────────────┘
```

## Por qué existe LambdaProcessor

SQS es un servicio **pasivo** — solo recibe y almacena mensajes, no puede hacer push hacia otros servicios. Por eso no es posible conectar SQS directamente a SNS. `LambdaProcessor` actúa como puente: se activa automáticamente cuando hay mensajes en `SourceQueue` (via Event Source Mapping) y los publica al `SNSTopic`.

## Recursos AWS

| Recurso | Tipo | Descripción |
|---|---|---|
| `LambdaTrigger` | `AWS::Lambda::Function` | Inicia el flujo enviando un mensaje JSON a SourceQueue |
| `LambdaProcessor` | `AWS::Lambda::Function` | Consume SourceQueue y publica al SNSTopic |
| `SourceQueue` | `AWS::SQS::Queue` | Cola de entrada estándar con VisibilityTimeout de 30s |
| `SourceDLQ` | `AWS::SQS::Queue` | Dead-letter queue de SourceQueue (maxReceiveCount=3) |
| `SnsTopic` | `AWS::SNS::Topic` | Topic que distribuye mensajes a sus suscriptores |
| `DestinationQueue` | `AWS::SQS::Queue` | Cola de salida donde llega el mensaje final |
| `DestinationDLQ` | `AWS::SQS::Queue` | Dead-letter queue de DestinationQueue (maxReceiveCount=3) |
| `SnsSubscription` | `AWS::SNS::Subscription` | Suscripción SNS→SQS hacia DestinationQueue |
| `LambdaProcessorESM` | `AWS::Lambda::EventSourceMapping` | Trigger automático de SourceQueue hacia LambdaProcessor |

## Estructura del proyecto

```
.
├── src/
│   ├── trigger.py          # Lambda que inicia el flujo
│   └── processor.py        # Lambda que puente SQS→SNS
├── tests/
│   ├── conftest.py                    # Fixtures compartidos
│   ├── test_trigger_properties.py     # Property tests de LambdaTrigger
│   ├── test_trigger_unit.py           # Unit tests de LambdaTrigger
│   ├── test_processor_properties.py   # Property tests de LambdaProcessor
│   ├── test_processor_unit.py         # Unit tests de LambdaProcessor
│   └── test_template.py               # Validación estructural del template
├── template.yaml           # CloudFormation template completo
├── architecture.drawio     # Diagrama de arquitectura
├── requirements-dev.txt    # Dependencias de desarrollo
└── README.md
```

## Formato del mensaje

### Mensaje enviado por LambdaTrigger

```json
{
  "source": "lambda-trigger",
  "timestamp": "2026-03-30T02:19:26.040252+00:00",
  "payload": {}
}
```

### Mensaje recibido en DestinationQueue (envelope SNS)

SNS envuelve el mensaje en su propio envelope. El campo `Message` contiene el JSON original:

```json
{
  "Type": "Notification",
  "MessageId": "1ddff87a-f1f4-5fd5-9b1b-9a392e05933e",
  "TopicArn": "arn:aws:sns:us-east-1:...",
  "Message": "{\"source\": \"lambda-trigger\", \"timestamp\": \"...\", \"payload\": {}}",
  "Timestamp": "2026-03-30T02:19:29.122Z"
}
```

## IAM — Principio de mínimo privilegio

| Role | Permisos |
|---|---|
| `LambdaTriggerRole` | `sqs:SendMessage` sobre SourceQueue únicamente |
| `LambdaProcessorRole` | `sqs:ReceiveMessage`, `sqs:DeleteMessage`, `sqs:GetQueueAttributes` sobre SourceQueue + `sns:Publish` sobre SnsTopic |

## Dead Letter Queues

Cuando un mensaje no puede ser procesado, SQS lo reintenta automáticamente. Después de 3 intentos fallidos (`maxReceiveCount=3`), el mensaje es movido a la DLQ correspondiente:

- `SourceDLQ`: mensajes que `LambdaProcessor` no pudo procesar tras 3 intentos
- `DestinationDLQ`: mensajes que no fueron eliminados de `DestinationQueue` tras 3 recepciones

> En producción, el consumidor final debe llamar a `DeleteMessage` después de procesar cada mensaje para evitar que lleguen a la DLQ.

## Prerrequisitos

- AWS CLI configurado con perfil válido
- Python 3.12
- Bucket S3 para el código Lambda

## Deploy

### 1. Instalar dependencias de desarrollo

```bash
pip install -r requirements-dev.txt
```

### 2. Ejecutar tests

```bash
pytest tests/ -v
```

### 3. Empaquetar el código Lambda

```bash
zip -j /tmp/trigger.zip src/trigger.py
zip -j /tmp/processor.zip src/processor.py
```

### 4. Subir a S3

```bash
aws s3 cp /tmp/trigger.zip s3://<tu-bucket>/lambda-sqs-sns-pipeline/trigger.zip --profile <tu-perfil>
aws s3 cp /tmp/processor.zip s3://<tu-bucket>/lambda-sqs-sns-pipeline/processor.zip --profile <tu-perfil>
```

### 5. Actualizar template.yaml

Reemplaza el `S3Bucket` en `LambdaTrigger` y `LambdaProcessor` con tu bucket.

### 6. Desplegar el stack

```bash
aws cloudformation deploy \
  --template-file template.yaml \
  --stack-name lambda-sqs-sns-pipeline \
  --capabilities CAPABILITY_IAM \
  --profile <tu-perfil> \
  --region us-east-1
```

### 7. Ver outputs del stack

```bash
aws cloudformation describe-stacks \
  --stack-name lambda-sqs-sns-pipeline \
  --query "Stacks[0].Outputs" \
  --profile <tu-perfil> \
  --region us-east-1
```

## Uso

### Invocar el pipeline

```bash
aws lambda invoke \
  --function-name <nombre-de-LambdaTrigger> \
  --profile <tu-perfil> \
  --region us-east-1 \
  output.json && cat output.json
```

Respuesta esperada:

```json
{"statusCode": 200, "body": {"messageId": "7290116f-...", "message": "Message sent successfully"}}
```

### Verificar mensajes en DestinationQueue

```bash
aws sqs receive-message \
  --queue-url <DestinationQueueUrl> \
  --profile <tu-perfil> \
  --region us-east-1 \
  --output json | python3 -c "
import sys, json
data = json.load(sys.stdin)
for m in data.get('Messages', []):
    body = json.loads(m['Body'])
    payload = json.loads(body['Message'])
    print(json.dumps(payload, indent=2))
"
```

### Ver cuántos mensajes hay en la cola

```bash
aws sqs get-queue-attributes \
  --queue-url <DestinationQueueUrl> \
  --attribute-names ApproximateNumberOfMessages \
  --profile <tu-perfil> \
  --region us-east-1
```

### Eliminar el stack

```bash
aws cloudformation delete-stack \
  --stack-name lambda-sqs-sns-pipeline \
  --profile <tu-perfil> \
  --region us-east-1
```

## Tests

El proyecto usa **pytest** + **hypothesis** para property-based testing.

| Archivo | Tipo | Qué valida |
|---|---|---|
| `test_trigger_properties.py` | Property-based | Formato del mensaje y contrato de respuesta de LambdaTrigger |
| `test_trigger_unit.py` | Unit | Manejo de errores y campo `source` de LambdaTrigger |
| `test_processor_properties.py` | Property-based | Preservación del mensaje en LambdaProcessor |
| `test_processor_unit.py` | Unit | Propagación de excepciones y múltiples registros en LambdaProcessor |
| `test_template.py` | Unit | Validación estructural del template CloudFormation |

### Propiedades verificadas

**Property 1** — Para cualquier invocación de `LambdaTrigger`, el mensaje enviado a SQS contiene `source == "lambda-trigger"` y un `timestamp` válido en ISO 8601.

**Property 2** — Para cualquier `MessageId` retornado por SQS, la respuesta de `LambdaTrigger` tiene `statusCode == 200` y `body.messageId` igual a ese `MessageId`.

**Property 3** — Para cualquier body de mensaje recibido por `LambdaProcessor`, el mensaje publicado a SNS es exactamente el mismo body sin modificaciones.

```bash
# Correr todos los tests
pytest tests/ -v

# Correr solo property tests
pytest tests/test_trigger_properties.py tests/test_processor_properties.py -v

# Correr con más ejemplos hypothesis
pytest tests/ -v --hypothesis-seed=0
```

## Diagrama

El archivo `architecture.drawio` contiene el diagrama completo de la arquitectura. Ábrelo en [app.diagrams.net](https://app.diagrams.net) arrastrando el archivo.
