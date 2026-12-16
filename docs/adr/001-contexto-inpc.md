# ADR-001: contexto explícito y descriptor INPC v2

Estado: aceptada. CON-001 y artefacto aprobados en B0; no se reinterpretan históricos.

## Contexto

Una coma separa niveles de clasificación y también partes de un genérico. Tomar el último segmento conserva un sufijo, pero no prueba el nombre completo. Las adquisiciones ya reciben nombres esperados y el lector admite contrastarlos con el título.

## Alternativas

Otra heurística de separación mantiene la ambigüedad. Consultar remotamente el catálogo durante el parsing introduce efectos y rompe offline. Propagar el contexto existente es suficiente y mantiene el parser independiente.

## Decisión

Sin contexto, devolver `generico=None` y `generico_verificado=False`, conservando título/ruta. Con contexto, comprobar coincidencia literal. `describir(..., genericos={id: nombre})` exige un mapa completo cuando se proporciona; obtener y obtener_lote lo construyen con las fichas validadas. Los algoritmos pasan a `inpc.csv.decimal.v2` e `inpc.csv.lote.decimal.v2`.

## Consecuencias y comprobación

Las firmas con contexto y sin contexto pueden diferir legítimamente. El consumidor que esperaba una cadena inferida debe proporcionar el nombre completo o tratar el valor desconocido. Las firmas entre algoritmos no se reinterpretan como comparables automáticamente. Las pruebas cubren comas múltiples, casos simples, determinismo, cambio de valor/fecha y consumo offline sin reescritura.

Los recursos anteriores siguen fijando la interpretación anterior. No se regeneran descriptores, índices ni snapshots. Reevaluar esta decisión solo si aparece un campo oficial inequívoco que identifique el genérico sin separar títulos.
