import os
import tempfile
import time
import subprocess
import sys
import docker
from django.conf import settings
from .models import Submission
from django.utils import timezone

try:
    docker_client = docker.from_env()
except docker.errors.DockerException as e:
    print(f"Warning: Docker not available: {e}")
    docker_client = None

class SecureCodeJudge:
    LANGUAGE_CONFIGS = {
        'python': {'filename': 'solution.py', 'compiled': False},
        'cpp': {'filename': 'solution.cpp', 'compiled': True},
        'c': {'filename': 'solution.c', 'compiled': True},
        'java': {'filename': 'Solution.java', 'compiled': True},
    }
    
    def __init__(self, submission):
        self.submission = submission
        self.problem = submission.problem
        self.language = submission.language
        self.config = self.LANGUAGE_CONFIGS.get(self.language)
        if not self.config:
            raise ValueError(f"Unsupported language: {self.language}")
        # Using local compilers, so no Docker requirement
    
    def judge(self):
        try:
            with tempfile.TemporaryDirectory() as temp_dir:
                self._run_all_test_cases(temp_dir)
        except Exception as e:
            self.submission.status = 'Runtime Error'
            self.submission.error = f"An unexpected judging system error occurred: {str(e)}"
        finally:
            self.submission.judged_at = timezone.now()
            self.submission.save()
    
    def _run_all_test_cases(self, temp_dir):
        test_cases = self.problem.testcase_set.all().order_by('id')
        if not test_cases.exists():
            self.submission.status = 'Runtime Error'
            self.submission.error = 'No test cases found for this problem.'
            return

        # First, check for compilation error with the first test case's input (or empty)
        if self.config['compiled']:
            first_input = test_cases.first().input_data if test_cases.first() else ""
            compile_result = self._run_single_test_case(temp_dir, self.submission.code, first_input, check_compile_only=True)
            if compile_result['status'] == 'Compilation Error':
                self.submission.status = 'Compilation Error'
                self.submission.error = compile_result.get('error', '')
            return
        
        total_time = 0.0
        max_memory = 0
        passed_count = 0
        for test_case in test_cases:
            result = self._run_single_test_case(temp_dir, self.submission.code, test_case.input_data)
            total_time += result.get('execution_time', 0.0)
            max_memory = max(max_memory, result.get('memory_used', 0))
            if result['status'] == 'Accepted' and result['output'] == test_case.expected_output.strip():
                passed_count += 1
            else:
                status = 'Wrong Answer' if result['status'] == 'Accepted' else result['status']
                self.submission.status = status
                self.submission.output = result.get('output', '')
                self.submission.error = result.get('error', '')
                self.submission.execution_time = total_time
                self.submission.memory_used = max_memory
                self.submission.test_cases_passed = passed_count
                self.submission.test_cases_total = test_cases.count()
                return
        
        self.submission.status = 'Accepted'
        self.submission.execution_time = total_time
        self.submission.memory_used = max_memory
        self.submission.test_cases_passed = passed_count
        self.submission.test_cases_total = test_cases.count()

    def _run_single_test_case(self, temp_dir, code, input_data, check_compile_only=False):
        # Preprocess C++ code to replace bits/stdc++.h
        if self.language == 'cpp':
            code = self._preprocess_cpp_code(code)
        
        filepath = self._create_solution_file(temp_dir, self.config['filename'], code)
        start_time = time.monotonic()
        
        # Use Docker if available, otherwise fall back to local execution
        if docker_client:
            try:
                if self.language == 'cpp':
                    return self._run_cpp_docker(temp_dir, code, input_data, check_compile_only)
                elif self.language == 'c':
                    return self._run_c_docker(temp_dir, code, input_data, check_compile_only)
                elif self.language == 'java':
                    return self._run_java_docker(temp_dir, code, input_data, check_compile_only)
                elif self.language == 'python':
                    return self._run_python_docker(temp_dir, code, input_data, check_compile_only)
                else:
                    return {'status': 'Runtime Error', 'error': 'Unsupported language', 'execution_time': 0.0, 'memory_used': 0}
            except Exception as e:
                execution_time = time.monotonic() - start_time
                return {'status': 'Runtime Error', 'error': f'Docker execution failed: {str(e)}', 'execution_time': execution_time, 'memory_used': 0}
        else:
            # Fallback to local execution
            try:
                if self.language == 'cpp':
                    # Compile C++
                    compile_proc = subprocess.run(['g++', '-std=c++17', '-O2', '-o', os.path.join(temp_dir, 'solution'), filepath], capture_output=True, text=True, cwd=temp_dir)
                    if compile_proc.returncode != 0:
                        return {'status': 'Compilation Error', 'error': compile_proc.stderr, 'execution_time': 0.0, 'memory_used': 0}
                    # Run
                    run_proc = subprocess.run([os.path.join(temp_dir, 'solution')], input=input_data, capture_output=True, text=True, timeout=self.problem.time_limit, cwd=temp_dir)
                elif self.language == 'c':
                    compile_proc = subprocess.run(['gcc', '-O2', '-o', os.path.join(temp_dir, 'solution'), filepath], capture_output=True, text=True, cwd=temp_dir)
                    if compile_proc.returncode != 0:
                        return {'status': 'Compilation Error', 'error': compile_proc.stderr, 'execution_time': 0.0, 'memory_used': 0}
                    run_proc = subprocess.run([os.path.join(temp_dir, 'solution')], input=input_data, capture_output=True, text=True, timeout=self.problem.time_limit, cwd=temp_dir)
                elif self.language == 'java':
                    compile_proc = subprocess.run(['javac', filepath], capture_output=True, text=True, cwd=temp_dir)
                    if compile_proc.returncode != 0:
                        return {'status': 'Compilation Error', 'error': compile_proc.stderr, 'execution_time': 0.0, 'memory_used': 0}
                    run_proc = subprocess.run(['java', 'Solution'], input=input_data, capture_output=True, text=True, timeout=self.problem.time_limit, cwd=temp_dir)
                elif self.language == 'python':
                    run_proc = subprocess.run([sys.executable, filepath], input=input_data, capture_output=True, text=True, timeout=self.problem.time_limit, cwd=temp_dir)
                else:
                    return {'status': 'Runtime Error', 'error': 'Unsupported language', 'execution_time': 0.0, 'memory_used': 0}

                execution_time = time.monotonic() - start_time
                if run_proc.returncode != 0:
                    return {'status': 'Runtime Error', 'error': run_proc.stderr, 'output': run_proc.stdout, 'execution_time': execution_time, 'memory_used': 0}
                return {'status': 'Accepted', 'output': run_proc.stdout.strip(), 'execution_time': execution_time, 'memory_used': 0}
            except subprocess.TimeoutExpired:
                return {'status': 'Time Limit Exceeded', 'error': f'Timed out after {self.problem.time_limit}s', 'execution_time': self.problem.time_limit, 'memory_used': 0}
            except Exception as e:
                execution_time = time.monotonic() - start_time
                return {'status': 'Runtime Error', 'error': str(e), 'execution_time': execution_time, 'memory_used': 0}

    def _preprocess_cpp_code(self, code):
        """Replace #include<bits/stdc++.h> with individual includes for better compatibility."""
        if '#include<bits/stdc++.h>' in code:
            includes = '''#include <iostream>
#include <vector>
#include <string>
#include <algorithm>
#include <map>
#include <set>
#include <queue>
#include <stack>
#include <cmath>
#include <cstring>
#include <cstdio>
#include <cstdlib>
#include <climits>
#include <cassert>
#include <bitset>
#include <deque>
#include <list>
#include <utility>
#include <sstream>
#include <fstream>
#include <iomanip>
#include <numeric>
#include <functional>
#include <unordered_map>
#include <unordered_set>
#include <random>
#include <chrono>
#include <complex>
#include <array>
#include <tuple>
#include <type_traits>
#include <initializer_list>
#include <memory>
#include <thread>
#include <mutex>
#include <condition_variable>
#include <future>
#include <atomic>
#include <regex>
#include <locale>
#include <codecvt>
#include <cctype>
#include <cwctype>
#include <cwchar>
#include <cuchar>
#include <cstddef>
#include <cstdint>
#include <cstdarg>
#include <csetjmp>
#include <csignal>
#include <ctime>
#include <cerrno>
#include <cfloat>
#include <ciso646>
#include <cinttypes>'''
            code = code.replace('#include<bits/stdc++.h>', includes)
        return code

    def _run_python_docker(self, temp_dir, code, input_data, check_compile_only=False):
        """Run Python code in Docker container."""
        try:
            # Create Python file
            py_file = os.path.join(temp_dir, 'solution.py')
            with open(py_file, 'w', encoding='utf-8') as f:
                f.write(code)
            
            # Create input file
            input_file = os.path.join(temp_dir, 'input.txt')
            with open(input_file, 'w', encoding='utf-8') as f:
                f.write(input_data)
            
            # Run in Python Docker container with simpler approach
            command = f'sh -c "echo \'{input_data}\' | python /workspace/solution.py"'
            container = docker_client.containers.run(
                'python:3.9-slim',
                command=command,
                volumes={temp_dir: {'bind': '/workspace', 'mode': 'rw'}},
                working_dir='/workspace',
                detach=True,
                mem_limit=f'{self.problem.memory_limit}m',
                network_disabled=True,
                pids_limit=20
            )
            
            try:
                result = container.wait(timeout=self.problem.time_limit + 2)
                output = container.logs(stdout=True, stderr=False).decode('utf-8', errors='ignore').strip()
                error = container.logs(stdout=False, stderr=True).decode('utf-8', errors='ignore').strip()
                
                if result['StatusCode'] == 0:
                    return {'status': 'Accepted', 'output': output, 'execution_time': 0.0, 'memory_used': 0}
                else:
                    return {'status': 'Runtime Error', 'error': error or 'Runtime error occurred', 'execution_time': 0.0, 'memory_used': 0}
            except Exception as e:
                return {'status': 'Time Limit Exceeded', 'error': f'Timed out after {self.problem.time_limit}s', 'execution_time': self.problem.time_limit, 'memory_used': 0}
            finally:
                container.remove(force=True)
                
        except Exception as e:
            return {'status': 'Runtime Error', 'error': str(e), 'execution_time': 0.0, 'memory_used': 0}

    def _run_cpp_docker(self, temp_dir, code, input_data, check_compile_only=False):
        """Run C++ code in Docker container."""
        try:
            # Create C++ file
            cpp_file = os.path.join(temp_dir, 'solution.cpp')
            with open(cpp_file, 'w', encoding='utf-8') as f:
                f.write(code)
            
            # Create input file
            input_file = os.path.join(temp_dir, 'input.txt')
            with open(input_file, 'w', encoding='utf-8') as f:
                f.write(input_data)
            
            if check_compile_only:
                command = 'g++ -std=c++17 -O2 -o solution solution.cpp'
            else:
                command = f'sh -c "g++ -std=c++17 -O2 -o solution solution.cpp && echo \'{input_data}\' | ./solution"'
            
            # Run in C++ Docker container
            container = docker_client.containers.run(
                'gcc:latest',
                command=command,
                volumes={temp_dir: {'bind': '/workspace', 'mode': 'rw'}},
                working_dir='/workspace',
                detach=True,
                mem_limit=f'{self.problem.memory_limit}m',
                network_disabled=True,
                pids_limit=20
            )
            
            try:
                result = container.wait(timeout=self.problem.time_limit + 2)
                output = container.logs(stdout=True, stderr=False).decode('utf-8', errors='ignore').strip()
                error = container.logs(stdout=False, stderr=True).decode('utf-8', errors='ignore').strip()
                
                if result['StatusCode'] == 0:
                    return {'status': 'Accepted', 'output': output, 'execution_time': 0.0, 'memory_used': 0}
                else:
                    if 'g++' in error or 'compilation' in error.lower():
                        return {'status': 'Compilation Error', 'error': error, 'execution_time': 0.0, 'memory_used': 0}
                    else:
                        return {'status': 'Runtime Error', 'error': error or 'Runtime error occurred', 'execution_time': 0.0, 'memory_used': 0}
            except Exception as e:
                return {'status': 'Time Limit Exceeded', 'error': f'Timed out after {self.problem.time_limit}s', 'execution_time': self.problem.time_limit, 'memory_used': 0}
            finally:
                container.remove(force=True)
                
        except Exception as e:
            return {'status': 'Runtime Error', 'error': str(e), 'execution_time': 0.0, 'memory_used': 0}

    def _run_java_docker(self, temp_dir, code, input_data, check_compile_only=False):
        """Run Java code in Docker container."""
        try:
            # Extract class name
            import re
            class_match = re.search(r'class\s+(\w+)', code)
            if not class_match:
                return {'status': 'Compilation Error', 'error': 'No class found in Java code', 'execution_time': 0.0, 'memory_used': 0}
            
            class_name = class_match.group(1)
            
            # Create Java file
            java_file = os.path.join(temp_dir, f'{class_name}.java')
            with open(java_file, 'w', encoding='utf-8') as f:
                f.write(code)
            
            # Create input file
            input_file = os.path.join(temp_dir, 'input.txt')
            with open(input_file, 'w', encoding='utf-8') as f:
                f.write(input_data)
            
            if check_compile_only:
                command = f'javac {class_name}.java'
            else:
                command = f'sh -c "javac {class_name}.java && echo \'{input_data}\' | java {class_name}"'
            
            # Run in Java Docker container
            container = docker_client.containers.run(
                'openjdk:11-jdk-slim',
                command=command,
                volumes={temp_dir: {'bind': '/workspace', 'mode': 'rw'}},
                working_dir='/workspace',
                detach=True,
                mem_limit=f'{self.problem.memory_limit}m',
                network_disabled=True,
                pids_limit=20
            )
            
            try:
                result = container.wait(timeout=self.problem.time_limit + 2)
                output = container.logs(stdout=True, stderr=False).decode('utf-8', errors='ignore').strip()
                error = container.logs(stdout=False, stderr=True).decode('utf-8', errors='ignore').strip()
                
                if result['StatusCode'] == 0:
                    return {'status': 'Accepted', 'output': output, 'execution_time': 0.0, 'memory_used': 0}
                else:
                    if 'javac' in error or 'compilation' in error.lower():
                        return {'status': 'Compilation Error', 'error': error, 'execution_time': 0.0, 'memory_used': 0}
                    else:
                        return {'status': 'Runtime Error', 'error': error or 'Runtime error occurred', 'execution_time': 0.0, 'memory_used': 0}
            except Exception as e:
                return {'status': 'Time Limit Exceeded', 'error': f'Timed out after {self.problem.time_limit}s', 'execution_time': self.problem.time_limit, 'memory_used': 0}
            finally:
                container.remove(force=True)
                
        except Exception as e:
            return {'status': 'Runtime Error', 'error': str(e), 'execution_time': 0.0, 'memory_used': 0}

    def _run_c_docker(self, temp_dir, code, input_data, check_compile_only=False):
        """Run C code in Docker container."""
        try:
            # Create C file
            c_file = os.path.join(temp_dir, 'solution.c')
            with open(c_file, 'w', encoding='utf-8') as f:
                f.write(code)
            
            # Create input file
            input_file = os.path.join(temp_dir, 'input.txt')
            with open(input_file, 'w', encoding='utf-8') as f:
                f.write(input_data)
            
            if check_compile_only:
                command = 'gcc -O2 -o solution solution.c'
            else:
                command = f'sh -c "gcc -O2 -o solution solution.c && echo \'{input_data}\' | ./solution"'
            
            # Run in C Docker container
            container = docker_client.containers.run(
                'gcc:latest',
                command=command,
                volumes={temp_dir: {'bind': '/workspace', 'mode': 'rw'}},
                working_dir='/workspace',
                detach=True,
                mem_limit=f'{self.problem.memory_limit}m',
                network_disabled=True,
                pids_limit=20
            )
            
            try:
                result = container.wait(timeout=self.problem.time_limit + 2)
                output = container.logs(stdout=True, stderr=False).decode('utf-8', errors='ignore').strip()
                error = container.logs(stdout=False, stderr=True).decode('utf-8', errors='ignore').strip()
                
                if result['StatusCode'] == 0:
                    return {'status': 'Accepted', 'output': output, 'execution_time': 0.0, 'memory_used': 0}
                else:
                    if 'gcc' in error or 'compilation' in error.lower():
                        return {'status': 'Compilation Error', 'error': error, 'execution_time': 0.0, 'memory_used': 0}
                    else:
                        return {'status': 'Runtime Error', 'error': error or 'Runtime error occurred', 'execution_time': 0.0, 'memory_used': 0}
            except Exception as e:
                return {'status': 'Time Limit Exceeded', 'error': f'Timed out after {self.problem.time_limit}s', 'execution_time': self.problem.time_limit, 'memory_used': 0}
            finally:
                container.remove(force=True)
                
        except Exception as e:
            return {'status': 'Runtime Error', 'error': str(e), 'execution_time': 0.0, 'memory_used': 0}

    def _create_solution_file(self, directory, filename, code):
        filepath = os.path.join(directory, filename)
        with open(filepath, 'w', encoding='utf-8') as f:
            f.write(code)
        return filepath

def judge_submission(submission_id):
    try:
        submission = Submission.objects.get(id=submission_id)
    except Submission.DoesNotExist:
        return f"Submission with ID {submission_id} not found."
    
    judge = SecureCodeJudge(submission)
    judge.judge()