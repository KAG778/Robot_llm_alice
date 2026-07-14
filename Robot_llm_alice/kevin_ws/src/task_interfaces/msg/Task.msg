string task_id
string name
string skill_name
string[] dependencies
KeyValue[] params
uint8 status
uint8 retry_count
uint8 max_retries
float64 created_at
float64 started_at
float64 completed_at
string error_message
string result_data

# Status constants
uint8 STATUS_PENDING = 0
uint8 STATUS_RUNNING = 1
uint8 STATUS_COMPLETED = 2
uint8 STATUS_FAILED = 3
uint8 STATUS_CANCELLED = 4
uint8 STATUS_REPLANNING = 5
