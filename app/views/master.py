from datetime import datetime
import json
import threading

from django.http import JsonResponse
from django.shortcuts import render
from collections import defaultdict
from datetime import datetime
import json
import threading
from django.http import HttpResponseNotAllowed, JsonResponse
from django.shortcuts import render
import pytz
from django.utils import timezone  
from django.db.models import Q
import serial.tools.list_ports


from app.models import TableSixData, measure_data, parameter_settings,Master_settings,comport_settings

def get_available_com_ports():
    return [port.device for port in serial.tools.list_ports.comports()]


def master(request):
    if request.method == 'POST':
        try:
            # Retrieve the data from the request body
            data = json.loads(request.body.decode('utf-8'))
            print("data", data)
            
            # Extract fields
            selected_value = data.get('selectedValue')
                        
            dataArray = data.get('data', [])
            print("data array",dataArray)

            for row in dataArray:
                # Access fields
                parameterName = row.get('parameterName')
                probeNumber = row.get('probeNumber')
                a = row.get('a')
                a1 = row.get('a1')
                b = row.get('b')
                b1 = row.get('b1')
                e = row.get('e')
                d = row.get('d')
                o1 = row.get('o1')
                operatorValues = row.get('operatorValues')
                shiftValues = row.get('shiftValues')
                machineValues = row.get('machineValues')
                dateTime = row.get('dateTime')
                selectedValue = row.get('selectedValue')
                selectedMastering = row.get('selectedMastering')

              
                 # Convert date string to naive datetime object
                date_obj = datetime.strptime(dateTime, '%d/%m/%Y %I:%M:%S %p')
                print("date_obj", date_obj)

               

               
                print("parameterName",parameterName)
                print("probeNumber",probeNumber)
                print("a",a)
                print("a1",a1)
                print("b",b)
                print("b1",b1)
                print("e",e)
                print("d",d)
                print("o1",o1)
                print("operatorValues",operatorValues)
                print("shiftValues",shiftValues)
                print("machineValues",machineValues)
                print("selected values:",selectedValue)
                print("selectedMastering",selectedMastering)

                # Save each row to the Master_settings model
                Master_settings.objects.create(
                    probe_no=probeNumber,
                    a=a,
                    a1=a1,
                    b=b,
                    b1=b1,
                    e=e,
                    d=d,
                    o1=o1,
                    parameter_name=parameterName,
                    selected_value=selectedValue,
                    selected_mastering=selectedMastering,
                    operator=operatorValues,
                    shift=shiftValues,
                    machine=machineValues,
                    date_time=date_obj,
                )

           # Filtering logic based on selected_value and selected_mastering
            filtered_data = parameter_settings.objects.filter(
                model_id=selected_value,
                hide_checkbox=False,
                attribute=False
            ).exclude(
                measurement_mode__in=["RUNOUT", "DIAMETER", "TAP"]  # Exclude records with "TIR" or "TAP" in measurement_mode
            ).values().order_by('id')


            filtered_data_single = parameter_settings.objects.filter(
                    model_id=selected_value,
                    hide_checkbox=False,
                    attribute=False
                ).exclude(
                    measurement_mode__in=["RUNOUT", "DIAMETER", "TAP"]
                ).filter(
                    analog_zero__isnull=False,
                    reference_value__isnull=False
                ).values_list('parameter_name', flat=True).order_by('id')
            print("filtered_data_single",filtered_data_single)


            # # Fetching data from Master_settings
            # last_stored_parameter = {
            #     item['parameter_name']: item 
            #     for item in Master_settings.objects.filter(
            #         selected_value=selected_value, 
            #         parameter_name__in=filtered_data.values_list('parameter_name', flat=True)
            #     ).values()
            # }
            
            last_stored_parameter = {
                item['parameter_name']: item 
                for item in Master_settings.objects.filter(
                    selected_value=selected_value, 
                    parameter_name__in=filtered_data.values_list('parameter_name', flat=True)
                ).values()
            }


            # Print e, d, and o1 values
            for param_name, values in last_stored_parameter.items():
                id = values.get('id')
                e = values.get('e')
                d = values.get('d')
                o1 = values.get('o1')
                b = values.get('b')
                b1 = values.get('b1')
                print(f"Parameter: {param_name}, id:{id}, e: {e}, d: {d}, o1: {o1}, b: {b}, b1: {b1}")


            response_data = {
                'message': 'Successfully received the selected values.',
                'selectedValue': selected_value,
                'parameter_names': [item['parameter_name'] for item in filtered_data],
                'analog_zero': [item['analog_zero'] for item in filtered_data],
                'reference_value': [item['reference_value'] for item in filtered_data],
                'low_mv': [],
                'high_mv': [],
                'probe_no': [item['probe_no'] for item in filtered_data],
                'mastering': [item['mastering'] for item in filtered_data],
                'nominal': [item['nominal'] for item in filtered_data],
                'lsl': [item['lsl'] for item in filtered_data],
                'usl': [item['usl'] for item in filtered_data],
                'utl': [item['utl'] for item in filtered_data],
                'ltl': [item['ltl'] for item in filtered_data],
                'job_dia': [item['job_dia'] for item in filtered_data],
                'digits': [item['digits'] for item in filtered_data],
                'e_values': [last_stored_parameter.get(item['parameter_name'], {}).get('e') for item in filtered_data],
                'd_values': [last_stored_parameter.get(item['parameter_name'], {}).get('d') for item in filtered_data],
                'o1_values': [last_stored_parameter.get(item['parameter_name'], {}).get('o1') for item in filtered_data],
                'b_values': [last_stored_parameter.get(item['parameter_name'], {}).get('b') for item in filtered_data],
                'b1_values': [last_stored_parameter.get(item['parameter_name'], {}).get('b1') for item in filtered_data],
                'id': [last_stored_parameter.get(item['parameter_name'], {}).get('id') for item in filtered_data],
                'filtered_data_single': list(filtered_data_single),

            }

            # Add custom logic to handle low_mv and high_mv fallback
            for item in filtered_data:
                if item.get('low_mv') is not None and item.get('high_mv') is not None:
                    response_data['low_mv'].append(item['low_mv'])
                    response_data['high_mv'].append(item['high_mv'])
                else:
                    # Fallback to analog_zero and reference_value
                    response_data['low_mv'].append(item['analog_zero'])
                    response_data['high_mv'].append(item['reference_value'])

            return JsonResponse(response_data)
        
        except json.JSONDecodeError as e:
            return JsonResponse({'error': 'Invalid JSON format in the request body'}, status=400)
        except Exception as e:
            print(f"Unexpected error: {e}")
            return JsonResponse({'error': 'Internal Server Error'}, status=500)
        
    elif request.method == 'GET':

        context = {}   # ✅ FIX 1: DEFINE CONTEXT FIRST

        
        try:

            settings_list = list(comport_settings.objects.values(
                'card', 'com_port', 'baud_rate', 'bytesize', 'stopbits', 'parity'
            ))

            # Your initial queryset for part_model_values
            part_model_values = measure_data.objects.values_list('part_model', flat=True).distinct()
            print('part_model_values:', part_model_values)

            operator_values = ', '.join(measure_data.objects.values_list('operator', flat=True))
            print('operator_values:', operator_values)

            shift_values = ', '.join(measure_data.objects.values_list('shift', flat=True))
            print('shift_values:', shift_values)

            machine_values = ', '.join(measure_data.objects.values_list('machine', flat=True))
            print('machine_values:', machine_values)

            ports_string = ''

            # Get all comport settings
            all_comport_settings = list(comport_settings.objects.values_list('com_port', 'baud_rate', 'parity', 'stopbits', 'bytesize', 'card'))

            print('ypur data for thsi card is this:',all_comport_settings)
            # Find indices where card is "plc"
            plc_settings = [entry for entry in all_comport_settings if entry[5].strip().upper() == "PLC"]
            print('Filtered PLC Data:', plc_settings)  # Debugging Output


            if plc_settings:
                # Unzip the filtered data into separate lists
                comport_com_port, comport_baud_rate, comport_parity, comport_stopbit, comport_databit, comport_card = zip(*plc_settings)
            else:
                # No matching PLC entries found
                comport_com_port = []
                comport_baud_rate = []
                comport_parity = []
                comport_stopbit = []
                comport_databit = []
                comport_card = []

            print('Filtered PLC Cards:', comport_card)
            print('Filtered Baud Rates:', comport_baud_rate)
            print('Filtered COM Ports:', comport_com_port)

            com_ports = get_available_com_ports()
            print('Available COM Ports:', com_ports)


            if part_model_values:
                part_model_list = list(part_model_values)

                part_data = list(
                    TableSixData.objects.filter(
                        part_model__in=part_model_list
                    ).values('part_no', 'char_lmt')
                )

                



            if com_ports:
                # Get all matching ports
                matching_ports = [port for port in comport_com_port if port in com_ports]
                if matching_ports:
                    ports_string = ' '.join(matching_ports)  # Convert list to space-separated string
                    print('Matching COM ports found:', ports_string)
                else:
                    ports_string = ' '.join(com_ports)  # Convert list to space-separated string
                    print('No matching COM port found. Sending all available ports:', ports_string)
            else:
                ports_string = 'No COM ports available'
                print(ports_string)


            context = {
                'part_model_values': part_model_values,
                'operator_values': operator_values,
                'shift_values': shift_values,
                'machine_values':machine_values,
                'settings_json': json.dumps(settings_list),
                'comport_com_port': ' '.join(comport_com_port),  
                'ports_string': ports_string,  
                'comport_baud_rate': ' '.join(map(str, comport_baud_rate)),  
                'comport_parity': ' '.join(comport_parity),  
                'comport_stopbit': ' '.join(map(str, comport_stopbit)),  
                'comport_databit': ' '.join(map(str, comport_databit)),
                'comport_card': ' '.join(comport_card),
                'part_data': json.dumps(part_data),   # ✅ IMPORTANT
                
            }

        except Exception as e:
            print(f'Exception: {e}')
            return JsonResponse({'key': 'value'})
        
    
   
    return render(request, 'app/master.html', context)