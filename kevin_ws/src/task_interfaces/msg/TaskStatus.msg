string task_id
string task_name
uint8 status
float32 progress
string message
float64 timestamp

# Status constants
uint8 STATUS_PENDING = 0
uint8 STATUS_RUNNING = 1
uint8 STATUS_COMPLETED = 2
uint8 STATUS_FAILED = 3
uint8 STATUS_CANCELLED = 4
uint8 STATUS_REPLANNING = 5
