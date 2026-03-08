"""
PyInstaller 빌드 스크립트
실행: python build_exe.py
결과: dist/CAD_구멍카운터.exe (단일 EXE 파일)
"""

import subprocess
import sys
import os

def main():
    # PyInstaller 설치 확인
    try:
        import PyInstaller
        print(f"PyInstaller {PyInstaller.__version__} 감지됨")
    except ImportError:
        print("PyInstaller 설치 중...")
        subprocess.check_call([sys.executable, "-m", "pip", "install", "pyinstaller"])
        print("PyInstaller 설치 완료")

    # 빌드 명령
    cmd = [
        sys.executable, "-m", "PyInstaller",
        "--onefile",                    # 단일 EXE
        "--windowed",                   # 콘솔 창 숨기기
        "--name", "CAD_HoleCounter",    # EXE 이름
        "--clean",                      # 이전 빌드 캐시 삭제
        "--noconfirm",                  # 기존 파일 덮어쓰기
        # ezdxf 내부 데이터 파일 포함
        "--collect-data", "ezdxf",
        "--hidden-import", "ezdxf",
        "--hidden-import", "ezdxf.addons",
        "--hidden-import", "ezdxf.entities",
        "--hidden-import", "ezdxf.layouts",
        "gui_app.py",
    ]

    print("\n빌드 시작...")
    print(f"명령: {' '.join(cmd)}\n")

    result = subprocess.run(cmd, cwd=os.path.dirname(os.path.abspath(__file__)))

    if result.returncode == 0:
        exe_path = os.path.join("dist", "CAD_HoleCounter.exe")
        print(f"\n{'='*50}")
        print(f"  빌드 성공!")
        print(f"  EXE 파일: {os.path.abspath(exe_path)}")
        print(f"{'='*50}")
        print(f"\n이 EXE 파일 하나만 복사하면 Python 없이도 실행 가능합니다.")
    else:
        print(f"\n빌드 실패 (코드: {result.returncode})")
        sys.exit(1)


if __name__ == "__main__":
    main()
